"""
Comprehensive Unit & Regression Tests for Evidence Quality Safeguards,
Spatial Pixel Distribution, and Land-Cover Confidence Terminology.
"""
from datetime import date
import numpy as np
import pytest

from agents.crop_agent import crop_agent
from agents.reasoning_agent import reasoning_agent
from agents.report_agent import _mock_report
from agents.vision_agent import vision_agent
from utils.pdfexport import build_pdf

HINGOLI_POLY = {
    "type": "Polygon",
    "coordinates": [[
        [77.100, 19.700], [77.120, 19.700], [77.120, 19.720], [77.100, 19.720], [77.100, 19.700]
    ]],
}

AKOLA_BUILTUP_POLY = {
    "type": "Polygon",
    "coordinates": [[
        [76.990, 20.695], [77.010, 20.695], [77.010, 20.710], [76.990, 20.710], [76.990, 20.695]
    ]],
}


# ===========================================================================
# 1. Evidence Quality: Spatial Distribution & Minimum Pixel Thresholds
# ===========================================================================

def test_single_valid_pixel_leaves_measurements_available_but_classification_uncertain():
    """A single valid pixel in a 100-pixel AOI (1% coverage) cannot support parcel-level crop classification."""
    ndvi_grid = np.full((10, 10), np.nan, dtype=np.float32)
    ndvi_grid[0, 0] = 0.65  # Single pixel

    state = {
        "polygon_geojson": HINGOLI_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": ndvi_grid,
        "crop_ndvi": ndvi_grid,
        "valid_pixels_pct": 1.0,  # 1% coverage
        "quality_metrics": {"aoi_pixels": 100},
        "ndvi_timeseries": [0.25, 0.54, 0.74, 0.31],
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "uncertain"
    assert out["crop_type"] == "uncertain"
    assert "insufficient for confident crop classification" in out["crop_decision_reason"]


def test_very_sparse_valid_pixels_prevents_crop_classification():
    """5 valid pixels in 100-pixel AOI distributed across quadrants still fails the 15-pixel/10% threshold."""
    ndvi_grid = np.full((10, 10), np.nan, dtype=np.float32)
    # 5 pixels placed across multiple quadrants so it doesn't fail quadrant check first
    ndvi_grid[1, 1] = 0.60  # Q1
    ndvi_grid[1, 8] = 0.60  # Q2
    ndvi_grid[8, 1] = 0.60  # Q3
    ndvi_grid[8, 8] = 0.60  # Q4
    ndvi_grid[5, 5] = 0.60  # Center

    state = {
        "polygon_geojson": HINGOLI_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": ndvi_grid,
        "crop_ndvi": ndvi_grid,
        "valid_pixels_pct": 5.0,
        "quality_metrics": {"aoi_pixels": 100},
        "ndvi_timeseries": [0.25, 0.54, 0.74, 0.31],
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "uncertain"
    assert out["crop_type"] == "uncertain"
    assert "insufficient for confident crop classification" in out["crop_decision_reason"]


def test_valid_pixels_concentrated_in_one_corner_prevents_crop_classification():
    """Usable pixels concentrated exclusively in a single quadrant fail the spatial distribution check."""
    ndvi_grid = np.full((16, 16), np.nan, dtype=np.float32)
    # Put 20 valid pixels exclusively in top-left quadrant (rows 0..3, cols 0..4)
    ndvi_grid[:4, :5] = 0.31

    state = {
        "polygon_geojson": HINGOLI_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": ndvi_grid,
        "crop_ndvi": ndvi_grid,
        "valid_pixels_pct": 20.0,
        "quality_metrics": {"aoi_pixels": 100},
        "ndvi_timeseries": [0.25, 0.54, 0.74, 0.31],
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "uncertain"
    assert out["crop_type"] == "uncertain"
    assert "spatially concentrated in a single quadrant" in out["crop_decision_reason"]


def test_adequately_distributed_valid_pixels_allow_classification():
    """Adequately distributed valid pixels (>15 pixels, across multiple quadrants, >=10%) allow classification."""
    ndvi_grid = np.full((16, 16), np.nan, dtype=np.float32)
    # Populate distributed pixels across all 4 quadrants
    ndvi_grid[2:5, 2:5] = 0.31    # Q1
    ndvi_grid[2:5, 10:13] = 0.31  # Q2
    ndvi_grid[10:13, 2:5] = 0.31  # Q3
    ndvi_grid[10:13, 10:13] = 0.31# Q4

    state = {
        "polygon_geojson": HINGOLI_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": ndvi_grid,
        "crop_ndvi": ndvi_grid,
        "valid_pixels_pct": 36.0,
        "quality_metrics": {"aoi_pixels": 100},
        "ndvi_timeseries": [0.25, 0.54, 0.74, 0.31],  # Observed cotton curve
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "identified"
    assert out["crop_type"] in ("cotton", "soybean")


def test_all_nan_and_infinite_values_render_measurements_unavailable():
    """Non-finite or zero-count valid pixels render measurements and classification unavailable."""
    ndvi_grid = np.full((16, 16), np.nan, dtype=np.float32)
    state = {
        "polygon_geojson": HINGOLI_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "ndvi": ndvi_grid,
        "crop_ndvi": ndvi_grid,
        "valid_pixels_pct": 0.0,
    }
    out = crop_agent(state)
    assert out["crop_decision_status"] == "unavailable"
    assert out["crop_type"] == "uncertain"
    assert out["crop_confidence"] == 0.0


# ===========================================================================
# 2. Terminology & Land-Cover Confidence Consistency
# ===========================================================================

def test_no_crop_heuristic_confidence_terminology_in_reasoning_and_reports():
    """Verify that no_crop confidence is framed as a heuristic land-cover context score,
    not a calibrated probability of zero crops."""
    state = {
        "polygon_geojson": AKOLA_BUILTUP_POLY,
        "date_start": date(2026, 6, 1),
        "date_end": date(2026, 9, 15),
        "crop_ndvi": np.full((32, 32), 0.12, dtype=np.float32),
        "valid_pixels_pct": 100.0,
    }
    crop_out = crop_agent(state)
    assert crop_out["crop_type"] == "no_crop"
    assert crop_out["crop_decision_status"] == "no_crop"
    assert crop_out["crop_confidence"] == 0.95

    vis_out = vision_agent(crop_out)
    reason_out = reasoning_agent(vis_out)

    assert "heuristic context confidence" in reason_out["diagnosis_reasoning"]
    assert "not a calibrated probability" in reason_out["diagnosis_reasoning"]

    # Markdown report generation check
    report = _mock_report(reason_out, advisory_matches=[])
    assert "Non-Agricultural Ground" in report
    assert "land-cover heuristic confidence" in report

    # PDF generation check
    pdf_bytes = build_pdf(report, meta={
        "district": reason_out["district"],
        "season": reason_out["season"],
        "crop_type": reason_out["crop_type"],
        "generated_at": "2026-10-30",
    })
    assert len(pdf_bytes) > 500
