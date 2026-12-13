"""
Agronomic Diagnosis Validity and Evidence-Provenance Regression Tests
---------------------------------------------------------------------
Verifies that:
1. Nutrient deficiency is framed as a cautious spectral canopy-vigor anomaly /
   unconfirmed hypothesis rather than a confirmed biological reality.
2. Uncalibrated heuristic rule scores are not presented as calibrated probabilities.
3. Weather queries are temporally anchored to genuine satellite scene acquisition dates.
4. Missing weather data is handled transparently without fabricating rainfall.
5. ReportValidator rejects unhedged claims of proven nutrient deficiency.
6. The generated report prominently features the scene observation date and explicit denominators.
"""
from datetime import date
from unittest.mock import patch, MagicMock
import numpy as np
import pytest

from agents.vision_agent import _heuristic_classify, vision_agent
from agents.reasoning_agent import reasoning_agent
from agents.report_agent import _mock_report, report_agent
from agents.report_validator import validate_report
from utils.weather import get_recent_weather


def test_vision_heuristic_score_is_rule_based_and_not_calibrated():
    """Confirms that the vision agent score is a deterministic rule-based formula
    (0.50 + stressed_fraction), not a calibrated posterior probability."""
    # Create an array where 13% of pixels are below 0.3 NDVI
    n_total = 100
    ndvi = np.full(n_total, 0.45, dtype=np.float32)
    ndvi[:13] = 0.20  # 13% stressed (<0.3)
    
    label, score = _heuristic_classify(ndvi, ndmi=np.full(n_total, 0.15))
    
    assert label == "nutrient_deficiency"
    # Rule formula: round(min(0.5 + 0.13, 0.85), 3) -> 0.63
    assert score == 0.63
    assert 0.0 <= score <= 1.0


def test_reasoning_agent_frames_nutrient_deficiency_as_hypothesis():
    """Confirms reasoning agent frames nutrient deficiency as a spectral anomaly hypothesis
    and demands soil/tissue laboratory testing rather than claiming a confirmed deficiency."""
    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[77.10, 19.70], [77.14, 19.70], [77.14, 19.74], [77.10, 19.74], [77.10, 19.70]]],
        },
        "vision_classification": "nutrient_deficiency",
        "vision_confidence": 0.63,
        "date_end": date(2024, 4, 30),
        "provenance": {"acquisition_date": "2024-02-05T05:33:31.935000Z"},
    }
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}):
        out = reasoning_agent(state)
        
        assert "Nutrient-Stress Hypothesis" in out["diagnosis"]
        assert "Spectral Canopy-Vigor Anomaly" in out["diagnosis"]
        # Verify reasoning lines explicitly caution against definitive claims
        reasoning = out["diagnosis_reasoning"]
        assert "uncalibrated" in reasoning.lower()
        assert "cannot establish a biological nutrient deficiency" in reasoning
        assert "soil testing" in reasoning.lower()


def test_reasoning_agent_aligns_weather_to_scene_acquisition_date():
    """Confirms reasoning agent anchors weather retrieval to the historical satellite scene
    acquisition date (e.g. 2024-02-05) rather than the query window end date (e.g. 2024-04-30)."""
    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[77.10, 19.70], [77.14, 19.70], [77.14, 19.74], [77.10, 19.74], [77.10, 19.70]]],
        },
        "vision_classification": "healthy",
        "vision_confidence": 0.88,
        "date_end": date(2024, 4, 30),
        "provenance": {"acquisition_date": "2024-02-05T05:33:31.935000Z"},
    }
    with patch("agents.reasoning_agent.get_recent_weather") as mock_weather:
        mock_weather.return_value = {"total_rainfall_mm": 0.0, "days": 14, "source": "open-meteo"}
        reasoning_agent(state)
        
        # Verify get_recent_weather was called with 2024-02-05, NOT 2024-04-30!
        called_args = mock_weather.call_args[0]
        assert called_args[2] == date(2024, 2, 5)


def test_reasoning_agent_falls_back_to_date_end_if_no_acquisition_date():
    """When acquisition date is not present in provenance or state, date_end is used as fallback."""
    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[77.10, 19.70], [77.14, 19.70], [77.14, 19.74], [77.10, 19.74], [77.10, 19.70]]],
        },
        "vision_classification": "healthy",
        "vision_confidence": 0.88,
        "date_end": date(2024, 4, 30),
        "provenance": {},
    }
    with patch("agents.reasoning_agent.get_recent_weather") as mock_weather:
        mock_weather.return_value = {"total_rainfall_mm": 3.6, "days": 14, "source": "open-meteo"}
        reasoning_agent(state)
        
        called_args = mock_weather.call_args[0]
        assert called_args[2] == date(2024, 4, 30)


def test_report_validator_rejects_unhedged_nutrient_deficiency_certainty():
    """ReportValidator must reject statements that claim satellite data confirms or proves nutrient deficiency."""
    bad_report = """## Crop Health Report
### Diagnosis
Satellite confirms nutrient deficiency and nitrogen starvation across the acreage.
### Recommendation
Conduct soil sampling and field verification."""
    res = validate_report(bad_report, {})
    assert res["is_valid"] is False
    assert any("nutrient deficiency" in v.lower() for v in res["violations"])


def test_report_validator_allows_cautious_nutrient_hypotheses():
    """ReportValidator must accept cautious hypotheses that explicitly state satellite data cannot confirm deficiency."""
    good_report = """## Crop Health Report
### Diagnosis
Observed spectral canopy-vigor anomaly consistent with a possible nutrient-stress hypothesis.
However, satellite spectral reflectance cannot confirm a biological nutrient deficiency without soil testing.
### Recommendation
Conduct physical ground survey and laboratory soil nutrient analysis."""
    res = validate_report(good_report, {})
    assert res["is_valid"] is True
    assert "no_unsupported_nutrient_deficiency_claims" in res["passed_checks"]


def test_mock_report_prominently_displays_observation_date_and_denominators():
    """The generated report must show observation date, heuristic score disclaimer,
    and explicit denominators."""
    state = {
        "diagnosis": "Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)",
        "risk_level": "medium",
        "vision_confidence": 0.63,
        "crop_type": "uncertain",
        "crop_confidence": 0.45,
        "district": "Hingoli",
        "season": "rabi",
        "diagnosis_reasoning": "Moderate NDVI variation observed.",
        "crop_agent_notes": "Species uncertain.",
        "indices_quality": {"ndvi": {"status": "calculated", "formula": "(NIR-Red)/(NIR+Red)"}},
        "surface_fractions": {"vegetation": 0.504, "bare_surface": 0.479, "water_surface": 0.0},
        "quality_metrics": {"crop_usable_pixel_pct": 98.3},
        "valid_pixels_pct": 98.3,
        "weather": {"total_rainfall_mm": 0.0, "days": 14, "target_date": "2024-02-05", "source": "Open-Meteo"},
        "provenance": {
            "acquisition_date": "2024-02-05T05:33:31.935000Z",
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "is_synthetic_imagery": False,
            "scene_id": "S2B_43QGB_20240205_0_L2A",
            "cloud_threshold_pct": 30,
        },
    }
    report = _mock_report(state, advisory_matches=[])
    
    assert "**Observation Date:** 2024-02-05" in report
    assert "Historical Sentinel-2 L2A archive observation" in report
    assert "Uncalibrated rule score; not a calibrated probability" in report
    assert "Denominator: AOI pixels" in report
    # Crop uncertain must use neutral surface assessment title and omit numerical score
    assert "## Surface Assessment — Crop Identity Uncertain" in report
    assert "Crop Identity Uncertain (Single observation insufficient for species discrimination)" in report
    assert "Agricultural Area" not in report
    assert "45% spectral match score" not in report
    # Surface categories must use explicit heuristic names
    assert "Estimated vegetation-like signal (NDVI >= 0.25)" in report
    assert "Estimated low-NDVI surface (NDVI < 0.25)" in report
    assert "Active vegetative canopy is observed" not in report
    assert "An estimated vegetation-like spectral signal is present in pixels meeting the NDVI threshold" in report


def test_synthetic_phenology_provenance_explicitly_disclosed():
    """Verify that when multi-date satellite catalog query is not executed,
    stages 1-3 are explicitly flagged as synthetic/demonstration, and the
    uncalibrated 45% score is excluded from the headline."""
    from agents.crop_agent import crop_agent

    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[77.10, 19.70], [77.14, 19.70], [77.14, 19.74], [77.10, 19.74], [77.10, 19.70]]],
        },
        "date_end": date(2024, 2, 5),
        "crop_ndvi": np.full((20, 20), 0.54, dtype=np.float32),
        "diagnosis": "Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)",
        "risk_level": "medium",
        "vision_confidence": 0.63,
        "diagnosis_reasoning": "Observed moderate canopy variation.",
        "district": "Hingoli",
        "season": "rabi",
        "provenance": {"is_synthetic_imagery": True, "execution_mode": "mock", "acquisition_date": "2024-02-05T05:33:31.935000Z"},
    }

    out = crop_agent(state)

    # Phenology provenance tracking
    prov = out["phenology_provenance"]
    assert prov["is_synthetic_series"] is True
    assert prov["synthetic_stages"] == [0, 1, 2]
    assert prov["observed_stages"] == [3]
    assert "simulated" in prov["provenance_note"].lower()

    # Crop is marked uncertain
    assert out["crop_type"] == "uncertain"
    assert out["crop_decision_status"] == "uncertain"
    # Uncalibrated score is tracked in notes, not as a confirmed probability
    assert "uncalibrated" in out["crop_decision_reason"].lower()
    assert "cannot resolve crop species" in out["crop_decision_reason"]

    # When report is generated, headline omits the 45% numerical score and uses neutral heading
    rep = _mock_report(out, advisory_matches=[])
    assert "## Surface Assessment — Crop Identity Uncertain" in rep
    assert "Crop Identity Uncertain (Single observation insufficient for species discrimination)" in rep
    assert "Agricultural Area" not in rep
    assert "45% spectral match score" not in rep


def test_weather_distinguishes_genuine_zero_from_missing_or_failed():
    """Verify that genuine 0.0 mm rainfall has observations_count == 14 and source == 'open-meteo',
    while network errors, malformed responses, or incomplete days preserve unavailable status with total_rainfall_mm is None."""
    # 1. API exception
    with patch("requests.get", side_effect=Exception("Connection refused")):
        w_fail = get_recent_weather(19.72, 77.12, date(2024, 2, 5), days=14)
        assert w_fail["total_rainfall_mm"] is None
        assert "unavailable" in w_fail["source"]
        assert w_fail["observations_count"] == 0

    # 2. Malformed / empty response
    with patch("requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"daily": {"precipitation_sum": []}}
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        w_empty = get_recent_weather(19.72, 77.12, date(2024, 2, 5), days=14)
        assert w_empty["total_rainfall_mm"] is None
        assert "unavailable" in w_empty["source"]

    # 3. Incomplete daily records (e.g. 13 days instead of requested 14)
    with patch("requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "daily": {
                "time": [f"2024-01-{d:02d}" for d in range(23, 32)] + [f"2024-02-{d:02d}" for d in range(1, 5)],  # 13 days
                "precipitation_sum": [0.0] * 13,
            }
        }
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        w_incomp = get_recent_weather(19.72, 77.12, date(2024, 2, 5), days=14)
        assert w_incomp["total_rainfall_mm"] is None
        assert "incomplete data" in w_incomp["source"]
        assert w_incomp["observations_count"] == 13




def test_weather_fencepost_exact_14_day_window():
    """Verify that get_recent_weather queries start_date = end - 13 days to get
    exactly 14 daily records inclusive of start and end dates."""
    with patch("requests.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "daily": {
                "time": [f"2024-01-{d:02d}" for d in range(23, 32)] + [f"2024-02-{d:02d}" for d in range(1, 6)],
                "precipitation_sum": [0.0] * 14,
            }
        }
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        w = get_recent_weather(19.72, 77.12, date(2024, 2, 5), days=14)

        assert w["days"] == 14
        assert w["observations_count"] == 14
        assert w["window_start"] == "2024-01-23"
        assert w["window_end"] == "2024-02-05"
        assert w["total_rainfall_mm"] == 0.0
        assert len(w["daily_precipitation"]) == 14
        assert len(w["daily_dates"]) == 14

        # Verify exact URL parameters passed to requests.get
        called_url = mock_get.call_args[0][0]
        assert "start_date=2024-01-23" in called_url
        assert "end_date=2024-02-05" in called_url


def test_surface_fractions_and_quality_mask_accounting():
    """Verify that SCL 2 dark-area pixels and SCL 3 cloud shadows are distinct,
    surface categories sum to 100%, and grid cells partition strictly into AOI and outside."""
    from agents.geo_agent import evaluate_pixel_quality, _compute_indices, SCL_DARK_AREA_PIXELS, SCL_CLOUD_SHADOWS, SCL_UNCLASSIFIED, SCL_VEGETATION, SCL_NOT_VEGETATED

    h, w = 10, 10
    raster = np.full((h, w, 8), 0.2, dtype=np.float32)
    raster[..., 0] = 0.1  # Red
    raster[..., 3] = 0.5  # NIR
    raster[..., 7] = 1.0  # dataMask valid

    # Populate SCL classes:
    # 50 pixels SCL 4 (Vegetation)
    # 40 pixels SCL 5 (Not-vegetated)
    # 8 pixels SCL 7 (Unclassified)
    # 2 pixels SCL 2 (Dark area pixels)
    raster[:5, :, 6] = SCL_VEGETATION
    raster[5:9, :, 6] = SCL_NOT_VEGETATED
    raster[9, :8, 6] = SCL_UNCLASSIFIED
    raster[9, 8:, 6] = SCL_DARK_AREA_PIXELS

    square_aoi = {
        "type": "Polygon",
        "coordinates": [[[77.10, 19.70], [77.20, 19.70], [77.20, 19.80], [77.10, 19.80], [77.10, 19.70]]],
    }

    out = _compute_indices(raster, polygon_geojson=square_aoi)
    qm = out["quality_metrics"]
    counts = out["pixel_counts"]
    fracs = out["surface_fractions"]
    cnts = out["surface_counts"]

    # Check SCL 2 vs SCL 3 separation
    assert counts["dark_area_pixels"] == 2
    assert counts["cloud_shadow_pixels"] == 0
    assert qm["dark_area_fraction_pct"] == 2.0
    assert qm["pure_cloud_shadow_fraction_pct"] == 0.0

    # Check surface fractions sum to 1.0 (100.0%)
    total_frac = fracs["vegetation"] + fracs["bare_surface"] + fracs["water_surface"] + fracs["unclassified"]
    assert pytest.approx(total_frac, abs=1e-4) == 1.0

    # Check integer counts sum to denominator
    total_cnt = cnts["vegetation"] + cnts["bare_surface"] + cnts["water_surface"] + cnts["unclassified"]
    assert total_cnt == cnts["denominator"] == 100


def test_live_validation_fixture_authoritative_pixel_accounting():
    """Confirms authoritative pixel accounting for the live Hingoli Sentinel-2 validation scene:
    AOI Denominator: 126,265 pixels (100.0%)
    - SCL 4 (Clear Vegetation): 63,625 pixels (50.39%)
    - SCL 5 (Not-Vegetated): 60,472 pixels (47.89%)
    - SCL 4/5 Analysis Mask: 124,097 pixels (98.28%)
    - SCL 7 (Unclassified): 2,164 pixels (1.71%)
    - SCL 2 (Dark-area pixels): 4 pixels (0.003%)
    - Excluded/Unclassified (SCL 7 + SCL 2): 2,168 pixels (1.72%)
    - SCL 6 (Water): 0 pixels (0.00%)
    - Estimated vegetation-like signal (NDVI >= 0.25 in SCL 4/5): 113,594 pixels (89.96% of AOI, 91.54% of SCL 4/5)
      Decomposition: 63,608 (from SCL 4) + 49,986 (from SCL 5) = 113,594
    - Estimated low-NDVI surface (NDVI < 0.25 in SCL 4/5): 10,503 pixels (8.32% of AOI, 8.46% of SCL 4/5)
      Decomposition: 17 (from SCL 4) + 10,486 (from SCL 5) = 10,503
    - Total: 113,594 + 10,503 + 0 + 2,168 = 126,265 pixels (exact 100.0% partition).
    """
    total_aoi = 126265
    scl4 = 63625
    scl5 = 60472
    scl7 = 2164
    scl2 = 4
    water = 0

    scl4_5 = scl4 + scl5
    assert scl4_5 == 124097
    unclassified_total = scl7 + scl2
    assert unclassified_total == 2168
    assert scl4_5 + unclassified_total + water == total_aoi

    # NDVI threshold decomposition within SCL 4/5
    scl4_above_025 = 63608
    scl4_below_025 = 17
    assert scl4_above_025 + scl4_below_025 == scl4

    scl5_above_025 = 49986
    scl5_below_025 = 10486
    assert scl5_above_025 + scl5_below_025 == scl5

    veg_like = scl4_above_025 + scl5_above_025
    low_ndvi = scl4_below_025 + scl5_below_025

    assert veg_like == 113594
    assert low_ndvi == 10503
    assert veg_like + low_ndvi == scl4_5

    # Exhaustive partition of circular AOI
    assert veg_like + low_ndvi + water + unclassified_total == total_aoi

    # Verify report formatting with authoritative counts
    state = {
        "crop_type": "uncertain",
        "diagnosis": "Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)",
        "risk_level": "medium",
        "vision_confidence": 0.63,
        "diagnosis_reasoning": "Observed anomaly.",
        "surface_counts": {
            "vegetation": veg_like,
            "bare_surface": low_ndvi,
            "water_surface": water,
            "unclassified": unclassified_total,
            "denominator": total_aoi,
        },
        "surface_fractions": {
            "vegetation": round(veg_like / total_aoi, 4),
            "bare_surface": round(low_ndvi / total_aoi, 4),
            "water_surface": 0.0,
            "unclassified": round(unclassified_total / total_aoi, 4),
        },
        "quality_metrics": {
            "crop_usable_pixel_pct": round(scl4_5 / total_aoi * 100, 1),
            "scl4_vegetation_pixels": scl4,
            "scl5_not_vegetated_pixels": scl5,
            "unclassified_scl_pixels": scl7,
            "dark_area_pixels": scl2,
            "cloud_shadow_pixels": 0,
            "cloud_pixels": 0,
            "water_pixels": water,
            "nodata_pixels": 0,
        },
    }
    rep = _mock_report(state, advisory_matches=[])
    assert "Estimated vegetation-like signal (NDVI >= 0.25): 90.0% (113,594 pixels)" in rep
    assert "Estimated low-NDVI surface (NDVI < 0.25): 8.3% (10,503 pixels)" in rep
    assert "Water surface (SCL 6): 0.0% (0 pixels)" in rep
    assert "Quality-excluded / unclassified (SCL 7 unclassified + SCL 2 dark-area pixels): 1.7% (2,168 pixels)" in rep
    assert "Candidate SCL 4/5 Analysis Coverage" in rep
    assert "124,097 pixels / 126,265 AOI pixels" in rep


def test_neutral_wording_and_scl2_labeling_for_uncertain_crop():
    """Verify that uncertain crop assessments use neutral surface assessment headlines,
    exclude numerical similarity scores from the headline, and label SCL 2 as 'Dark-area pixels'."""
    from utils.crops import CROP_DISPLAY_NAMES

    assert CROP_DISPLAY_NAMES["uncertain"] == "Surface Assessment — Crop Identity Uncertain"

    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[77.10, 19.70], [77.20, 19.70], [77.20, 19.80], [77.10, 19.80], [77.10, 19.70]]],
        },
        "crop_type": "uncertain",
        "crop_confidence": 0.45,
        "crop_decision_reason": "Vegetated surface detected, but phenological trajectory is ambiguous.",
        "vision_confidence": 0.63,
        "phenology_provenance": {
            "is_synthetic_series": True,
            "synthetic_stages": [1, 2, 3],
            "observed_stages": [4],
            "provenance_note": "Multi-date NDVI curve is synthetic (stages 1-3 are simulated / modeled reference values).",
        },
        "diagnosis": "Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)",
        "risk_level": "medium",
        "diagnosis_reasoning": "Observed anomaly.",
        "mean_ndvi": 0.45,
        "mean_ndmi": 0.15,
        "mean_ndre": 0.35,
        "quality_metrics": {
            "scene_cloud_coverage_pct": 5.0,
            "cloud_coverage_pct": 0.0,
            "shadow_coverage_pct": 0.0,
            "dark_area_fraction_pct": 1.7,
            "usable_data_pct": 98.3,
            "scl_quality_flag": "clear",
        },
        "recent_weather": {
            "total_rainfall_mm": 0.0,
            "days": 14,
            "window_start": "2024-01-23",
            "window_end": "2024-02-05",
            "observations_count": 14,
            "source": "open-meteo",
        },
        "provenance": {"acquisition_date": "2024-02-05T05:33:31.935000Z", "scene_id": "S2B_TEST"},
    }

    report = _mock_report(state, advisory_matches=[])

    # 1. Headline must be neutral
    assert "## Surface Assessment — Crop Identity Uncertain" in report
    assert "Crop Identity Uncertain (Single observation insufficient for species discrimination)" in report
    # 2. Headline must NOT present the uncalibrated 45% score as a crop confidence
    assert "Crop Decision:** Surface Assessment — Crop Identity Uncertain (score: 45.0" not in report
    # 3. SCL 2 must be labeled 'Dark-area pixels (SCL 2)' without claiming topographic / sensor defects
    assert "Dark-area pixels (SCL 2)" in report
    assert "topographic" not in report.lower()
    assert "sensor dark feature" not in report.lower()
    # 4. Simulated phenology stages must be disclosed
    assert "simulated" in report.lower()
    # 5. Weather window must be explicitly stated
    assert "(2024-01-23 to 2024-02-05)" in report


def test_weather_incomplete_zeros_do_not_silently_become_zero_rainfall():
    """Verify that if observation window is incomplete (e.g. only 3 days received of 14),
    and precipitation values are 0.0, the pipeline returns total_rainfall_mm: None rather
    than fabricating a 0.0 mm total."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 0.0, 0.0],
            "time": ["2024-02-03", "2024-02-04", "2024-02-05"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.72, 77.12, date(2024, 2, 5), days=14)
        assert out["total_rainfall_mm"] is None
        assert "incomplete data" in out["source"]
        assert out["observations_count"] == 3



