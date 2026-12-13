"""
Regression tests for Streamlit dashboard comparison table formatting and
pre/post-run imagery status reporting (utils/dashboard.py used by app.py).
"""
import math
import pandas as pd

from utils.dashboard import (
    build_comparison_rows,
    describe_prerun_imagery_status,
    describe_result_imagery_source,
    format_confidence,
    format_ndvi_anomaly,
)


def _make_live_earth_search_result(
    diagnosis="Healthy Canopy",
    risk_level="low",
    crop_type="soybean",
    crop_confidence=0.42,
    district="Akola",
    ndvi_anomaly=None,
    acq_date="2023-10-28T05:33:31Z",
):
    return {
        "diagnosis": diagnosis,
        "risk_level": risk_level,
        "crop_type": crop_type,
        "crop_confidence": crop_confidence,
        "district": district,
        "baseline_ndvi": None,
        "baseline_status": "unavailable",
        "ndvi_anomaly": ndvi_anomaly,
        "provenance": {
            "execution_mode": "live",
            "is_synthetic_imagery": False,
            "provider": "Copernicus Sentinel-2 L2A (AWS Earth Search / Element 84)",
            "acquisition_date": acq_date,
            "scene_id": "S2B_43QGC_20231028_0_L2A",
        },
    }


def _make_fallback_result(
    diagnosis="Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)",
    risk_level="medium",
    crop_type="cotton",
    crop_confidence=0.35,
    district="Amravati",
    ndvi_anomaly=-0.12,
):
    return {
        "diagnosis": diagnosis,
        "risk_level": risk_level,
        "crop_type": crop_type,
        "crop_confidence": crop_confidence,
        "district": district,
        "baseline_ndvi": 0.48,
        "baseline_status": "synthetic_simulation",
        "ndvi_anomaly": ndvi_anomaly,
        "geo_fallback_note": "NOTICE: Live retrieval failed; reverted to synthetic mock raster.",
        "provenance": {
            "execution_mode": "live_fallback_to_mock",
            "is_synthetic_imagery": True,
            "provider": "Synthetic Raster Generator (Mock Mode)",
            "acquisition_date": "2023-10-28T10:30:00Z",
            "scene_id": "SYNTH-S2L2A-12345678",
        },
    }


def test_two_live_results_with_unavailable_baselines_render_without_crash():
    r1 = _make_live_earth_search_result(district="Akola", ndvi_anomaly=None)
    r2 = _make_live_earth_search_result(
        district="Hingoli", crop_type="tur", crop_confidence=0.38, ndvi_anomaly=None
    )
    results = [("Area 1", r1), ("Area 2", r2)]

    rows = build_comparison_rows(results)
    df = pd.DataFrame(rows)

    assert len(rows) == 2
    assert list(df["NDVI anomaly"]) == ["N/A", "N/A"]
    assert "Sentinel-2 (AWS Earth Search) (2023-10-28)" in rows[0]["Imagery source"]
    # Underlying result dicts must remain untouched for export/provenance
    assert r1["ndvi_anomaly"] is None
    assert r2["ndvi_anomaly"] is None


def test_ndvi_anomaly_and_other_table_fields_formatting():
    assert format_ndvi_anomaly(None) == "N/A"
    assert format_ndvi_anomaly(float("nan")) == "N/A"
    assert format_ndvi_anomaly(float("inf")) == "N/A"
    assert format_ndvi_anomaly(float("-inf")) == "N/A"
    assert format_ndvi_anomaly(True) == "N/A"
    assert format_ndvi_anomaly(0.0) == "+0.00"
    assert format_ndvi_anomaly(-0.0) == "+0.00"
    assert format_ndvi_anomaly(0.126) == "+0.13"
    assert format_ndvi_anomaly(-0.084) == "-0.08"

    assert format_confidence(None) == "N/A"
    assert format_confidence(float("nan")) == "N/A"
    assert format_confidence(0.42) == "42%"

    # Verify other None/NaN fields in comparison rows do not raise AttributeError/TypeError
    sparse_result = {
        "diagnosis": None,
        "risk_level": None,
        "crop_type": None,
        "crop_confidence": None,
        "district": None,
        "ndvi_anomaly": float("nan"),
        "provenance": {"execution_mode": "mock", "is_synthetic_imagery": True},
    }
    rows = build_comparison_rows([("Sparse", sparse_result)])
    assert rows[0]["Diagnosis"] == "Unavailable"
    assert rows[0]["Risk"] == "—"
    assert rows[0]["Crop"] == "—"
    assert rows[0]["Crop confidence"] == "N/A"
    assert rows[0]["District"] == "—"
    assert rows[0]["NDVI anomaly"] == "N/A"
    assert rows[0]["Imagery source"] == "Synthetic (Mock Mode)"


def test_prerun_imagery_status_earth_search_without_sentinel_hub_creds():
    status = describe_prerun_imagery_status(
        chosen_provider="earth_search",
        force_mock=False,
        has_sentinel_hub_creds=False,
    )
    assert status["is_mock_selected"] is False
    assert "AWS Earth Search" in status["label"]
    assert "AWS Earth Search" in status["message"]
    assert "Sentinel-2" in status["message"]
    assert "not yet fetched" in status["message"]

    mock_status = describe_prerun_imagery_status(
        chosen_provider="earth_search",
        force_mock=True,
        has_sentinel_hub_creds=False,
    )
    assert mock_status["is_mock_selected"] is True
    assert "Mock Mode" in mock_status["message"]


def test_comparison_mixed_earth_search_and_fallback_and_postrun_switch_independence():
    live_res = _make_live_earth_search_result(ndvi_anomaly=None)
    fallback_res = _make_fallback_result(ndvi_anomaly=-0.12)
    results = [("Field A (Live)", live_res), ("Field B (Fallback)", fallback_res)]

    rows_before = build_comparison_rows(results)
    assert rows_before[0]["Imagery source"] == "Sentinel-2 (AWS Earth Search) (2023-10-28)"
    assert rows_before[0]["NDVI anomaly"] == "N/A"
    assert rows_before[1]["Imagery source"] == "Live fallback -> Synthetic (Mock)"
    assert rows_before[1]["NDVI anomaly"] == "-0.12"

    # Simulate user switching the sidebar provider selection to Mock Mode after results exist:
    # pre-run status changes, but post-run result provenance & comparison rows stay identical.
    new_prerun = describe_prerun_imagery_status("earth_search", force_mock=True, has_sentinel_hub_creds=False)
    assert new_prerun["is_mock_selected"] is True
    rows_after = build_comparison_rows(results)
    assert rows_after == rows_before
    assert describe_result_imagery_source(live_res) == "Sentinel-2 (AWS Earth Search) (2023-10-28)"
    assert describe_result_imagery_source(fallback_res) == "Live fallback -> Synthetic (Mock)"
