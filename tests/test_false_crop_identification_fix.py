"""
Regression tests for AgriSense false crop-identification and evidence validation fix.
Verifies:
1. Mock raster with NaN indices prevents crop ranking.
2. Non-finite values preventing crop ranking.
3. Residential/built-up evidence suppressing unsupported crop identification (Akola urban core).
4. Missing land-cover evidence producing an uncertainty notice rather than an invented classification.
5. Mixed residential/agricultural AOIs handling.
6. Valid agricultural observations still allowing the existing crop-analysis workflow.
7. Consistent mock-mode labelling across user-facing outputs.
"""
from datetime import date
import numpy as np
import pytest

from agents.crop_agent import crop_agent
from agents.vision_agent import vision_agent
from agents.reasoning_agent import reasoning_agent
from agents.report_agent import _mock_report
from utils.districts import detect_ground_context


AKOLA_RESIDENTIAL_AOI = {
    "type": "Polygon",
    "coordinates": [[
        [76.990, 20.695], [77.010, 20.695], [77.010, 20.710], [76.990, 20.710], [76.990, 20.695]
    ]],
}

HINGOLI_RURAL_FIELD = {
    "type": "Polygon",
    "coordinates": [[
        [77.100, 19.700], [77.120, 19.700], [77.120, 19.720], [77.100, 19.720], [77.100, 19.700]
    ]],
}


def test_mock_raster_with_nan_indices_prevents_crop_ranking():
    """When NDVI contains only NaN values, crop ranking must be suppressed and return unavailable."""
    state = {
        "polygon_geojson": HINGOLI_RURAL_FIELD,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": np.full((32, 32), np.nan, dtype=np.float32),
        "crop_ndvi": np.full((32, 32), np.nan, dtype=np.float32),
        "valid_pixels_pct": 0.0,
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "unavailable"
    assert out["crop_type"] == "uncertain"
    assert out["crop_confidence"] == 0.0
    assert "non-finite" in out["crop_decision_reason"].lower() or "insufficient" in out["crop_decision_reason"].lower()


def test_non_finite_temporal_phenology_prevents_crop_ranking():
    """Non-finite values (NaN / Inf) in phenology series must return unavailable."""
    state = {
        "polygon_geojson": HINGOLI_RURAL_FIELD,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.full((16, 16), 0.50, dtype=np.float32),
        "ndvi_timeseries": [0.25, np.nan, 0.70, 0.35],
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "unavailable"
    assert out["crop_type"] == "uncertain"
    assert out["crop_confidence"] == 0.0
    assert "non-finite" in out["crop_decision_reason"].lower() or "invalid" in out["crop_decision_reason"].lower()


def test_akola_residential_built_up_suppresses_crop_prediction():
    """An AOI overlapping Akola residential / municipal core must be detected as non-agricultural
    and suppress crop prediction (no soybean prediction with 39% or RMS 0.032)."""
    # Verify independent land-cover detection
    ctx = detect_ground_context(AKOLA_RESIDENTIAL_AOI)
    assert ctx["is_non_agri"] is True
    assert "Akola" in ctx["category"] or "Urban" in ctx["category"] or "Residential" in ctx["category"]

    # Even if synthetic raster or landscaped vegetation presents high NDVI, crop identification is suppressed
    state = {
        "polygon_geojson": AKOLA_RESIDENTIAL_AOI,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.full((32, 32), 0.55, dtype=np.float32),
        "valid_pixels_pct": 100.0,
    }
    out = crop_agent(state)
    assert out["agricultural_area"] is False
    assert out["crop_type"] == "no_crop"
    assert out["crop_decision_status"] == "no_crop"
    assert out["crop_type"] != "soybean"
    assert "non-agricultural" in out["crop_decision_reason"].lower()

    # Downstream reasoning agent must diagnose as non-agricultural
    vision_out = vision_agent(out)
    reasoning_out = reasoning_agent(vision_out)
    assert reasoning_out["diagnosis"] == "No Crop Detected (Non-Agricultural Ground)"


def test_missing_land_cover_evidence_produces_uncertainty_notice():
    """When land-cover evidence is unverified and phenology is synthetic, crop identity must remain uncertain."""
    # Custom polygon in an unverified rural location
    unverified_poly = {
        "type": "Polygon",
        "coordinates": [[[76.50, 19.50], [76.52, 19.50], [76.52, 19.52], [76.50, 19.52], [76.50, 19.50]]],
    }
    state = {
        "polygon_geojson": unverified_poly,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.full((16, 16), 0.45, dtype=np.float32),
        "valid_pixels_pct": 100.0,
    }
    out = crop_agent(state)
    # Agricultural status is unverified -> crop identity must remain uncertain
    assert out["crop_type"] == "uncertain"
    assert out["crop_decision_status"] == "uncertain"
    assert "unverified" in out["crop_decision_reason"].lower() or "uncertain" in out["crop_decision_reason"].lower()


def test_mixed_residential_agricultural_aoi():
    """When an AOI has mixed land-cover (e.g. 35% canopy, 50% bare/built-up), mixed coverage is disclosed."""
    state = {
        "polygon_geojson": HINGOLI_RURAL_FIELD,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.array([0.45] * 35 + [0.10] * 65, dtype=np.float32).reshape(10, 10),
        "surface_fractions": {
            "vegetation": 0.35,
            "bare_surface": 0.50,
            "water_surface": 0.0,
            "unclassified": 0.15,
        },
        "valid_pixels_pct": 100.0,
    }
    out = crop_agent(state)
    assert "mixed" in out["crop_decision_reason"].lower()


def test_valid_agricultural_observations_allow_existing_workflow():
    """When verified agricultural land has observed multi-temporal phenology, existing workflow succeeds."""
    state = {
        "polygon_geojson": HINGOLI_RURAL_FIELD,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.full((16, 16), 0.70, dtype=np.float32),
        "ndvi_timeseries": [0.25, 0.54, 0.74, 0.31],  # Observed cotton signature
        "valid_pixels_pct": 100.0,
    }
    out = crop_agent(state)
    assert out["agricultural_area"] is True
    assert out["crop_type"] in ("cotton", "soybean")
    assert out["crop_decision_status"] == "identified"
    assert out["phenology_provenance"]["is_synthetic_series"] is False


def test_consistent_mock_mode_labelling_across_user_facing_outputs():
    """Reports generated in mock mode must prominently label demonstration data and distinguish it from live observations."""
    state = {
        "polygon_geojson": HINGOLI_RURAL_FIELD,
        "date_end": date(2026, 9, 15),
        "crop_type": "uncertain",
        "crop_confidence": 0.39,
        "crop_decision_reason": "Simulated phenology reference match for 'soybean'. Single-date observation.",
        "diagnosis": "Healthy Canopy",
        "risk_level": "low",
        "vision_confidence": 0.85,
        "diagnosis_reasoning": "Observed healthy spectral reflectance.",
        "surface_counts": {"vegetation": 80, "bare_surface": 20, "water_surface": 0, "unclassified": 0, "denominator": 100},
        "surface_fractions": {"vegetation": 0.80, "bare_surface": 0.20, "water_surface": 0.0, "unclassified": 0.0},
        "provenance": {
            "execution_mode": "mock",
            "is_synthetic_imagery": True,
            "provider": "Synthetic Raster Generator (Mock Mode)",
            "scene_id": "SYNTH-DEMO-1234",
            "acquisition_date": "2026-09-15T10:30:00Z",
        },
        "phenology_provenance": {
            "is_synthetic_series": True,
            "synthetic_stages": [0, 1, 2],
            "observed_stages": [3],
            "provenance_note": "Stages 1-3 are simulated reference values.",
        },
    }
    report = _mock_report(state, advisory_matches=[])
    assert "Synthetic Demonstration" in report or "Mock Mode" in report
    assert "SYNTH-DEMO-1234" in report
    assert "simulated" in report.lower()
