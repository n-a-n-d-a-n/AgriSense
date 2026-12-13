"""
Milestone 3 Regression Tests: AOI-Based Retry, Insufficient Imagery, & Rabi Boundary
----------------------------------------------------------------------------------
Verifies:
1. Cloudy tile (40% tile cloud) with clear field (85% valid AOI pixels) accepts on attempt 1.
2. Clear tile (5% tile cloud) with obscured field retries with untried scenes and accepts earlier clear scene.
3. Clearly observed water/bare field (100% index_usable, 0 crop_usable) is accepted without retrying.
4. All candidates obscured / repeated candidate terminates within retry limit with
   'Insufficient clear imagery for this field.', suppresses crop/stress conclusions,
   never falls back to synthetic, and remains visible in multi-area comparison.
5. Missing quality metadata remains unknown ('accepted_quality_unknown') vs provider outage ('live_fallback_to_mock' / error).
6. Rabi season-year boundary: Nov 2023 + Feb 2024 accepted together; Feb 2023 rejected.
"""
from datetime import date
from unittest.mock import patch
import numpy as np

from agents.crop_agent import collect_eligible_seasonal_observations
from agents.geo_agent import SCL_CLOUD_HIGH_PROBABILITY, SCL_VEGETATION, SCL_WATER
from agents.graph import run_pipeline
from agents.input_agent import input_agent
from utils.dashboard import build_comparison_rows
from utils.earth_search import NoNewScenesError


HINGOLI_FIELD = {
    "type": "Polygon",
    "coordinates": [[
        [77.100, 19.700], [77.120, 19.700], [77.120, 19.720], [77.100, 19.720], [77.100, 19.700]
    ]],
}


def _make_8band_raster(h=32, w=32, scl_val=SCL_VEGETATION, ndvi_high=True):
    raster = np.zeros((h, w, 8), dtype=np.float32)
    raster[..., 0] = 0.08 if ndvi_high else 0.06  # B04 Red
    raster[..., 1] = 0.12  # B03 Green
    raster[..., 2] = 0.10  # B02 Blue
    raster[..., 3] = 0.45 if ndvi_high else 0.03  # B08 NIR
    raster[..., 4] = 0.18 if ndvi_high else 0.02  # B11 SWIR
    raster[..., 5] = 0.25 if ndvi_high else 0.04  # B05 RedEdge
    raster[..., 6] = float(scl_val)
    raster[..., 7] = 1.0  # dataMask
    return raster


def test_cloudy_tile_clear_field_accepted_first_attempt():
    clear_raster = _make_8band_raster(scl_val=SCL_VEGETATION)
    # Mask ~15% of pixels as cloud -> ~85% clear field pixels
    clear_raster[:5, :, 6] = float(SCL_CLOUD_HIGH_PROBABILITY)
    meta = {
        "scene_id": "S2A_40PCT_TILE_CLEAR_FIELD",
        "datetime": "2023-10-25T05:33:31Z",
        "tile": "43QGA",
        "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
        "cloud_cover": 40.0,
        "is_synthetic": False,
        "resolution_m": 10.0,
    }

    with patch("utils.earth_search.fetch_imagery_earth_search", return_value=(clear_raster, 40.0, meta)), \
         patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}), \
         patch("utils.config.is_gemini_mock", return_value=True):
        out = run_pipeline(HINGOLI_FIELD, date(2023, 10, 15), date(2023, 10, 28), imagery_provider="earth_search")

    assert out["query_attempts"] == 1
    assert out["imagery_status"] == "accepted"
    assert out["provenance"]["scene_id"] == "S2A_40PCT_TILE_CLEAR_FIELD"
    assert len(out["attempt_history"]) == 1
    assert out["attempt_history"][0]["outcome"] == "accepted"
    assert out["attempt_history"][0]["tile_cloud_pct"] == 40.0
    assert out["attempt_history"][0]["field_usable_pct"] > 80.0


def test_clear_tile_obscured_field_retries_and_accepts_earlier_scene():
    obscured_raster = _make_8band_raster(scl_val=SCL_CLOUD_HIGH_PROBABILITY)
    clear_raster = _make_8band_raster(scl_val=SCL_VEGETATION)

    calls = []

    def _mock_earth_search(state, exclude_scene_ids=None, **kwargs):
        calls.append(set(exclude_scene_ids or ()))
        if "S2A_CLOUDY_OVER_FIELD" not in (exclude_scene_ids or ()):
            return obscured_raster, 5.0, {
                "scene_id": "S2A_CLOUDY_OVER_FIELD",
                "datetime": "2023-10-27T05:33:31Z",
                "tile": "43QGA",
                "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
                "cloud_cover": 5.0,
                "is_synthetic": False,
                "resolution_m": 10.0,
            }
        return clear_raster, 12.0, {
            "scene_id": "S2B_CLEAR_EARLIER",
            "datetime": "2023-10-12T05:33:31Z",
            "tile": "43QGA",
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "cloud_cover": 12.0,
            "is_synthetic": False,
            "resolution_m": 10.0,
        }

    with patch("utils.earth_search.fetch_imagery_earth_search", side_effect=_mock_earth_search), \
         patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}), \
         patch("utils.config.is_gemini_mock", return_value=True):
        out = run_pipeline(HINGOLI_FIELD, date(2023, 10, 20), date(2023, 10, 28), imagery_provider="earth_search")

    assert out["query_attempts"] == 2
    assert "S2A_CLOUDY_OVER_FIELD" in calls[1]
    assert out["imagery_status"] == "accepted"
    assert out["provenance"]["scene_id"] == "S2B_CLEAR_EARLIER"
    assert out["provenance"]["acquisition_date"] == "2023-10-12T05:33:31Z"
    assert "earlier scene used" in out["validation_notes"].lower()
    assert [a["scene_id"] for a in out["attempt_history"]] == ["S2A_CLOUDY_OVER_FIELD", "S2B_CLEAR_EARLIER"]
    assert [a["outcome"] for a in out["attempt_history"]] == ["retry", "accepted"]


def test_clearly_observed_water_field_accepted_without_retry():
    water_raster = _make_8band_raster(scl_val=SCL_WATER, ndvi_high=False)
    meta = {
        "scene_id": "S2A_CLEAR_WATER",
        "datetime": "2023-10-25T05:33:31Z",
        "tile": "43QGA",
        "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
        "cloud_cover": 2.0,
        "is_synthetic": False,
        "resolution_m": 10.0,
    }

    with patch("utils.earth_search.fetch_imagery_earth_search", return_value=(water_raster, 2.0, meta)), \
         patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}), \
         patch("utils.config.is_gemini_mock", return_value=True):
        out = run_pipeline(HINGOLI_FIELD, date(2023, 10, 15), date(2023, 10, 28), imagery_provider="earth_search")

    assert out["query_attempts"] == 1
    assert out["imagery_status"] == "accepted"
    assert out["crop_type"] == "no_crop"
    assert out["crop_decision_status"] == "no_crop"


def test_all_candidates_obscured_terminates_without_synthetic_and_stays_in_comparison():
    obscured_raster = _make_8band_raster(scl_val=SCL_CLOUD_HIGH_PROBABILITY)

    def _always_obscured_or_repeated(state, exclude_scene_ids=None, **kwargs):
        if "S2A_ONLY_SCENE" in (exclude_scene_ids or ()):
            raise NoNewScenesError("All candidate scenes already evaluated.")
        return obscured_raster, 5.0, {
            "scene_id": "S2A_ONLY_SCENE",
            "datetime": "2023-10-27T05:33:31Z",
            "tile": "43QGA",
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "cloud_cover": 5.0,
            "is_synthetic": False,
            "resolution_m": 10.0,
        }

    with patch("utils.earth_search.fetch_imagery_earth_search", side_effect=_always_obscured_or_repeated), \
         patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}), \
         patch("utils.config.is_gemini_mock", return_value=True):
        obscured_out = run_pipeline(HINGOLI_FIELD, date(2023, 10, 20), date(2023, 10, 28), imagery_provider="earth_search")

    assert obscured_out.get("error") is None
    assert obscured_out["imagery_status"] == "insufficient_clear_imagery"
    assert obscured_out["provenance"]["is_synthetic_imagery"] is False
    assert obscured_out["crop_decision_status"] == "unavailable"
    assert obscured_out["crop_confidence"] is None
    assert obscured_out["vision_classification"] == "unavailable"
    assert obscured_out["diagnosis"] == "Insufficient Clear Imagery for This Field"
    assert "insufficient clear imagery for this field" in obscured_out["report_markdown"].lower()

    # Keep visible alongside a succeeding field in comparison table
    good_out = {
        "diagnosis": "Healthy Canopy",
        "risk_level": "low",
        "crop_type": "uncertain",
        "crop_confidence": None,
        "district": "Akola",
        "ndvi_anomaly": None,
        "provenance": {
            "execution_mode": "live",
            "is_synthetic_imagery": False,
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "acquisition_date": "2023-10-25T05:33:31Z",
        },
    }
    rows = build_comparison_rows([("Obscured Field", obscured_out), ("Clear Field", good_out)])
    assert len(rows) == 2
    assert rows[0]["Area"] == "Obscured Field"
    assert rows[0]["Diagnosis"] == "Insufficient Clear Imagery For This Field"
    assert rows[0]["Crop confidence"] == "N/A"


def test_missing_quality_metadata_vs_provider_outage():
    # 1. Missing quality metadata remains unknown
    state = {
        "query_attempts": 1,
        "cloud_cover_pct": 10.0,
        "quality_metrics": {},
        "pixel_counts": {},
        "provenance": {"scene_id": "S2_NO_QM", "acquisition_date": "2023-10-25"},
    }
    res = input_agent(state)
    assert res["imagery_status"] == "accepted_quality_unknown"
    assert res["attempt_history"][0]["field_usable_pct"] is None

    # 2. Provider outage falls back to mock with explicit fallback provenance (when allowed)
    with patch("utils.earth_search.fetch_imagery_earth_search", side_effect=RuntimeError("HTTP 503 Service Unavailable")), \
         patch("utils.config.ALLOW_LIVE_FALLBACK_TO_MOCK", True), \
         patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}), \
         patch("utils.config.is_gemini_mock", return_value=True):
        out = run_pipeline(HINGOLI_FIELD, date(2023, 10, 15), date(2023, 10, 28), imagery_provider="earth_search")
    assert out["provenance"]["execution_mode"] == "live_fallback_to_mock"
    assert out["provenance"]["is_synthetic_imagery"] is True


def test_rabi_season_year_boundary_nov_2023_feb_2024_vs_feb_2023():
    series = [
        {"date": "2023-02-10", "scene_id": "S2_PREV_RABI", "usable_pixel_pct": 95.0, "usable_count": 380, "mean_ndvi": 0.42, "is_synthetic": False},
        {"date": "2023-11-15", "scene_id": "S2_CURR_RABI_NOV", "usable_pixel_pct": 90.0, "usable_count": 360, "mean_ndvi": 0.25, "is_synthetic": False},
        {"date": "2024-02-10", "scene_id": "S2_CURR_RABI_FEB", "usable_pixel_pct": 92.0, "usable_count": 368, "mean_ndvi": 0.55, "is_synthetic": False},
    ]
    state = {
        "date_end": date(2024, 2, 15),
        "seasonal_series": series,
        "provenance": {"is_synthetic_imagery": False, "acquisition_date": "2024-02-10T05:33:31Z"},
    }
    eligible = collect_eligible_seasonal_observations(state, "rabi", 0.55, min_required_pixels=30)
    assert [o["date"] for o in eligible] == ["2023-11-15", "2024-02-10"]
