import numpy as np
import pytest
from datetime import date
from agents.crop_agent import crop_agent
from utils.earth_search import fetch_multitemporal_series_earth_search

def test_spatial_distribution_clustered_subcell_rejected():
    """Verify that a single 4x4 sub-cell holding >=80% of usable pixels is flagged as concentrated."""
    h, w = 16, 16
    crop_ndvi = np.full((h, w), np.nan)
    # Put 16 pixels in top-left cell (rows 0-3, cols 0-3)
    crop_ndvi[0:4, 0:4] = 0.45
    # Put 2 pixels elsewhere so it's not single quadrant
    crop_ndvi[14, 14] = 0.45
    crop_ndvi[14, 1] = 0.45

    state = {
        "polygon_geojson": {"type": "Polygon", "coordinates": [[[77.10, 20.60], [77.12, 20.60], [77.12, 20.62], [77.10, 20.62], [77.10, 20.60]]]},
        "crop_ndvi": crop_ndvi,
        "ndvi": crop_ndvi,
        "valid_pixels_pct": 15.0,
        "quality_metrics": {
            "crop_usable_pixels": 18,
            "aoi_pixels": 256,
            "usable_pixel_pct": 15.0,
        },
        "indices_quality": {"ndvi": {"status": "calculated"}},
        "surface_fractions": {"vegetation": 0.15, "bare_surface": 0.85},
        "date_start": date(2023, 10, 1),
        "date_end": date(2023, 10, 30),
    }

    res = crop_agent(state)
    assert res["crop_decision_status"] == "uncertain"
    assert "spatially concentrated" in res["crop_decision_reason"].lower()


def test_spatial_distribution_contiguous_block_cluster_rejected():
    """Verify that a 2x2 contiguous sub-block holding >=90% of pixels across two quadrants is flagged."""
    h, w = 20, 20
    crop_ndvi = np.full((h, w), np.nan)
    # Put 20 pixels clustered near the center boundary (spanning quadrants but in a tight 2x2 cell cluster)
    crop_ndvi[8:12, 8:12] = 0.40
    crop_ndvi[18, 18] = 0.35 # 1 scattered pixel
    usable_count = int(np.sum(np.isfinite(crop_ndvi)))

    state = {
        "polygon_geojson": {"type": "Polygon", "coordinates": [[[77.10, 20.60], [77.12, 20.60], [77.12, 20.62], [77.10, 20.62], [77.10, 20.60]]]},
        "crop_ndvi": crop_ndvi,
        "ndvi": crop_ndvi,
        "valid_pixels_pct": 12.0,
        "quality_metrics": {
            "crop_usable_pixels": usable_count,
            "aoi_pixels": 400,
            "usable_pixel_pct": 12.0,
        },
        "indices_quality": {"ndvi": {"status": "calculated"}},
        "surface_fractions": {"vegetation": 0.12, "bare_surface": 0.88},
        "date_start": date(2023, 10, 1),
        "date_end": date(2023, 10, 30),
    }

    res = crop_agent(state)
    assert res["crop_decision_status"] == "uncertain"
    assert "spatially concentrated" in res["crop_decision_reason"].lower()


def test_small_aoi_sufficient_coverage_not_rejected():
    """Verify that a small AOI with high valid percentage and distributed pixels passes spatial check."""
    h, w = 6, 6
    crop_ndvi = np.full((h, w), 0.35) # 36 pixels, all valid, evenly distributed
    usable_count = 36

    state = {
        "polygon_geojson": {"type": "Polygon", "coordinates": [[[77.10, 20.60], [77.105, 20.60], [77.105, 20.605], [77.10, 20.605], [77.10, 20.60]]]},
        "crop_ndvi": crop_ndvi,
        "ndvi": crop_ndvi,
        "valid_pixels_pct": 100.0,
        "quality_metrics": {
            "crop_usable_pixels": usable_count,
            "aoi_pixels": 36,
            "usable_pixel_pct": 100.0,
        },
        "indices_quality": {"ndvi": {"status": "calculated"}},
        "surface_fractions": {"vegetation": 0.8, "bare_surface": 0.2},
        "date_start": date(2023, 10, 1),
        "date_end": date(2023, 10, 30),
    }

    res = crop_agent(state)
    # Should not be rejected due to spatial concentration or small absolute count
    assert "spatially concentrated" not in res["crop_decision_reason"].lower()


def test_multitemporal_series_structure():
    """Verify that fetch_multitemporal_series_earth_search returns genuine structure and handles limits."""
    poly = {
        "type": "Polygon",
        "coordinates": [[[77.100, 20.600], [77.104, 20.600], [77.104, 20.604], [77.100, 20.604], [77.100, 20.600]]]
    }
    # Test with narrow date window in 2023
    obs, meta = fetch_multitemporal_series_earth_search(
        poly,
        date_start=date(2023, 10, 20),
        date_end=date(2023, 10, 30),
        max_scenes=2,
    )
    assert isinstance(obs, list)
    assert isinstance(meta, dict)
    assert meta["is_synthetic"] is False
    assert "provenance_statement" in meta
    if len(obs) > 0:
        for o in obs:
            assert "date" in o
            assert "scene_id" in o
            assert "mean_ndvi" in o
            assert o["is_synthetic"] is False

