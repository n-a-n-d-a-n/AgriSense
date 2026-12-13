"""
Milestone 2 Regression Tests: Genuine Seasonal Evidence & Score Withholding
-------------------------------------------------------------------------
Verifies that:
1. Four clustered live observations produce a dated trajectory and withhold
   unsupported stage-based crop ranking (no simulated growth stages).
2. Unsorted dates, duplicate dates, non-finite readings, low-quality readings,
   synthetic entries, and out-of-season scenes are filtered/sorted deterministically,
   and current acquisition is counted once.
3. Single live scene / seasonal tracking disabled produces no simulated stages,
   withholds crop score (None -> 'N/A'), and preserves single-date canopy monitoring.
4. Mixed two-field run (live + live_fallback_to_mock) keeps independent provenance
   and scores across crop_agent, report_agent, and dashboard comparison rows.
5. Non-agricultural ('no_crop') handling is preserved in live mode.
"""
from datetime import date
from unittest.mock import patch
import numpy as np

from agents.crop_agent import crop_agent, collect_eligible_seasonal_observations
from agents.vision_agent import vision_agent
from agents.reasoning_agent import reasoning_agent
from agents.report_agent import report_agent
from utils.dashboard import build_comparison_rows


HINGOLI_FIELD = {
    "type": "Polygon",
    "coordinates": [[
        [77.100, 19.700], [77.120, 19.700], [77.120, 19.720], [77.100, 19.720], [77.100, 19.700]
    ]],
}

AKOLA_URBAN = {
    "type": "Polygon",
    "coordinates": [[
        [76.990, 20.695], [77.010, 20.695], [77.010, 20.710], [76.990, 20.710], [76.990, 20.695]
    ]],
}


def _live_state_base(seasonal_series=None, acq_date="2023-10-27T05:33:31Z", ndvi_val=0.48):
    crop_ndvi = np.full((20, 20), ndvi_val, dtype=np.float32)
    ndmi = np.full((20, 20), 0.22, dtype=np.float32)
    return {
        "polygon_geojson": HINGOLI_FIELD,
        "date_start": date(2023, 6, 1),
        "date_end": date(2023, 10, 31),
        "ndvi": crop_ndvi,
        "crop_ndvi": crop_ndvi,
        "ndmi": ndmi,
        "valid_pixels_pct": 85.0,
        "cloud_cover_pct": 5.0,
        "quality_metrics": {"aoi_pixels": 400, "crop_usable_pixels": 340, "usable_pixel_pct": 85.0},
        "indices_quality": {
            "ndvi": {"status": "calculated"},
            "ndmi": {"status": "calculated"},
            "ndre": {"status": "calculated"},
        },
        "surface_fractions": {"vegetation": 0.85, "bare_surface": 0.15, "water_surface": 0.0, "unclassified": 0.0},
        "seasonal_series": seasonal_series,
        "provenance": {
            "execution_mode": "live",
            "is_synthetic_imagery": False,
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "scene_id": "S2B_43QGA_20231027_0_L2A",
            "acquisition_date": acq_date,
        },
    }


def test_four_clustered_live_observations_show_trajectory_and_withhold_ranking():
    series = [
        {"date": "2023-10-02", "scene_id": "S2A_1", "usable_pixel_pct": 92.0, "usable_count": 368, "mean_ndvi": 0.62, "is_synthetic": False},
        {"date": "2023-10-12", "scene_id": "S2B_2", "usable_pixel_pct": 88.0, "usable_count": 352, "mean_ndvi": 0.56, "is_synthetic": False},
        {"date": "2023-10-22", "scene_id": "S2A_3", "usable_pixel_pct": 80.0, "usable_count": 320, "mean_ndvi": 0.51, "is_synthetic": False},
        {"date": "2023-10-27", "scene_id": "S2B_43QGA_20231027_0_L2A", "usable_pixel_pct": 85.0, "usable_count": 340, "mean_ndvi": 0.48, "is_synthetic": False},
    ]
    state = _live_state_base(seasonal_series=series, acq_date="2023-10-27T05:33:31Z", ndvi_val=0.48)

    out = crop_agent(state)
    assert out["crop_type"] == "uncertain"
    assert out["crop_decision_status"] == "uncertain"
    assert out["crop_confidence"] is None
    assert out["crop_scores"] == {}
    assert out["crop_confidence_map"] is None
    assert out["phenology_stage_labels"] == ["2023-10-02", "2023-10-12", "2023-10-22", "2023-10-27"]
    assert out["ndvi_timeseries"] == [0.62, 0.56, 0.51, 0.48]
    prov = out["phenology_provenance"]
    assert prov["is_synthetic_series"] is False
    assert prov["synthetic_stages"] == []
    assert prov["eligible_observation_count"] == 4
    assert prov["crop_ranking_withheld"] is True
    assert "insufficient seasonal evidence for crop identification" in out["crop_decision_reason"].lower()

    # Single-date canopy monitoring must still succeed downstream
    v_out = vision_agent(out)
    assert v_out["vision_classification"] == "healthy"
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}):
        r_out = reasoning_agent(v_out)
    assert r_out["diagnosis"] == "Vegetative Canopy (Unverified Crop Species)"


def test_unsorted_duplicates_nan_low_quality_and_synthetic_filtered():
    series = [
        {"date": "2023-10-22", "scene_id": "S2A_3", "usable_pixel_pct": 75.0, "usable_count": 300, "mean_ndvi": 0.50, "is_synthetic": False},
        {"date": "2023-06-15", "scene_id": "S2A_0_LOW", "usable_pixel_pct": 40.0, "usable_count": 160, "mean_ndvi": 0.24, "is_synthetic": False},
        # Duplicate on 2023-06-15 with higher usable_pixel_pct -> must win deterministically
        {"date": "2023-06-15", "scene_id": "S2A_0_BEST", "usable_pixel_pct": 91.0, "usable_count": 364, "mean_ndvi": 0.28, "is_synthetic": False},
        # Non-finite reading -> excluded
        {"date": "2023-07-10", "scene_id": "S2B_NAN", "usable_pixel_pct": 90.0, "usable_count": 360, "mean_ndvi": float("nan"), "is_synthetic": False},
        # Low-quality reading (<20% usable) -> excluded
        {"date": "2023-08-05", "scene_id": "S2A_CLOUDY", "usable_pixel_pct": 12.0, "usable_count": 48, "mean_ndvi": 0.65, "is_synthetic": False},
        # Synthetic reading -> excluded
        {"date": "2023-09-01", "scene_id": "SYNTH_FAKE", "usable_pixel_pct": 100.0, "usable_count": 400, "mean_ndvi": 0.72, "is_synthetic": True},
        # Out-of-season (Rabi Nov) and out-of-year (2022) -> excluded
        {"date": "2023-11-15", "scene_id": "S2_RABI", "usable_pixel_pct": 95.0, "usable_count": 380, "mean_ndvi": 0.30, "is_synthetic": False},
        {"date": "2022-09-10", "scene_id": "S2_2022", "usable_pixel_pct": 95.0, "usable_count": 380, "mean_ndvi": 0.70, "is_synthetic": False},
    ]
    state = _live_state_base(seasonal_series=series, acq_date="2023-10-22T05:33:31Z", ndvi_val=0.52)
    # Current acquisition on 2023-10-22 has 85% usable vs 75% in series -> counted once with 0.52
    eligible = collect_eligible_seasonal_observations(state, "kharif", 0.52, min_required_pixels=30)

    assert [o["date"] for o in eligible] == ["2023-06-15", "2023-10-22"]
    assert [o["mean_ndvi"] for o in eligible] == [0.28, 0.52]
    assert eligible[0]["scene_id"] == "S2A_0_BEST"


def test_single_live_scene_no_simulated_stages_and_monitoring_preserved():
    state = _live_state_base(seasonal_series=None, acq_date="2023-10-27T05:33:31Z", ndvi_val=0.22)
    # Create stressed pixels so vision_agent detects canopy vigor anomaly
    state["crop_ndvi"][:10, :] = 0.20

    out = crop_agent(state)
    assert out["phenology_stage_labels"] == ["2023-10-27"]
    assert len(out["ndvi_timeseries"]) == 1
    assert out["phenology_provenance"]["is_synthetic_series"] is False
    assert out["phenology_provenance"]["synthetic_stages"] == []
    assert out["phenology_provenance"]["eligible_observation_count"] == 1
    assert out["crop_confidence"] is None

    v_out = vision_agent(out)
    assert v_out["vision_classification"] == "nutrient_deficiency"
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}):
        r_out = reasoning_agent(v_out)
    with patch("utils.config.is_gemini_mock", return_value=True):
        rep_out = report_agent(r_out)

    assert rep_out["report_validation"]["is_valid"] is True
    assert "crop ranking withheld" in rep_out["report_markdown"].lower()
    rows = build_comparison_rows([("Single Scene", rep_out)])
    assert rows[0]["Crop confidence"] == "N/A"
    assert rows[0]["NDVI anomaly"] == "N/A"


def test_mixed_two_field_run_live_and_fallback_independent():
    live_state = _live_state_base(seasonal_series=None, acq_date="2023-10-27T05:33:31Z", ndvi_val=0.55)
    live_crop = crop_agent(live_state)
    live_vis = vision_agent(live_crop)
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 12.0, "days": 14, "source": "open-meteo"}):
        live_reas = reasoning_agent(live_vis)
    with patch("utils.config.is_gemini_mock", return_value=True):
        live_rep = report_agent(live_reas)

    fallback_state = {
        **_live_state_base(seasonal_series=None, acq_date="2023-10-27T10:30:00Z", ndvi_val=0.45),
        "provenance": {
            "execution_mode": "live_fallback_to_mock",
            "is_synthetic_imagery": True,
            "provider": "Synthetic Raster Generator (Mock Mode)",
            "scene_id": "SYNTH-S2L2A-AABBCCDD",
            "acquisition_date": "2023-10-27T10:30:00Z",
        },
    }
    fb_crop = crop_agent(fallback_state)
    fb_vis = vision_agent(fb_crop)
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}):
        fb_reas = reasoning_agent(fb_vis)
    with patch("utils.config.is_gemini_mock", return_value=True):
        fb_rep = report_agent(fb_reas)

    assert live_rep["phenology_provenance"]["is_synthetic_series"] is False
    assert live_rep["crop_confidence"] is None
    assert fb_rep["phenology_provenance"]["is_synthetic_series"] is True
    assert fb_rep["baseline_status"] == "synthetic_simulation"

    rows = build_comparison_rows([("Live Field", live_rep), ("Fallback Field", fb_rep)])
    assert rows[0]["Imagery source"] == "Sentinel-2 (AWS Earth Search) (2023-10-27)"
    assert rows[0]["Crop confidence"] == "N/A"
    assert rows[0]["NDVI anomaly"] == "N/A"
    assert rows[1]["Imagery source"] == "Live fallback -> Synthetic (Mock)"


def test_live_non_agricultural_no_crop_preserved():
    state = {
        **_live_state_base(seasonal_series=None, acq_date="2023-10-27T05:33:31Z", ndvi_val=0.14),
        "polygon_geojson": AKOLA_URBAN,
    }
    out = crop_agent(state)
    assert out["crop_type"] == "no_crop"
    assert out["crop_decision_status"] == "no_crop"
    assert out["crop_confidence"] == 0.95
