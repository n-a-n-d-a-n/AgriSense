"""
Milestone 8 Regression Tests: Planting Confirmation, Parcel Handoff & Monitoring Context
--------------------------------------------------------------------------------------
Verifies:
1. Explicit planting confirmation ("Record what I sowed"): never auto-created, separates
   planned vs actual values, keyed by field_id, idempotent updates.
2. "Monitor this field" handoff & receiving revalidation: preserves exact geometry,
   field_id, area; rejects incomplete or mismatched field records; clears cleanly.
3. Three acquisition fixtures for Pune parcel planned 2026-10-20, actual sown 2026-10-24:
   - 2026-10-20 -> -4 days (pre-sowing history)
   - 2026-10-24 -> 0 days (sowing-date baseline)
   - 2026-11-03 -> +10 days (post-sowing canopy observation)
   even when planned date and analysis date_end differ.
4. Separation of farmer-reported crop vs satellite classifier (ranking withheld stays
   empty/uncertain) vs biological growth stage vs cloudy/synthetic provenance.
5. Cross-field isolation (Field A -> Field B) and standalone monitoring without planting record.
6. PDF + Markdown export consistency and scientific validator compliance.
"""
import io
from datetime import date
from unittest.mock import patch

import numpy as np
import pdfplumber
import pytest
from shapely.geometry import box, mapping

from agents.graph import run_pipeline
from utils.crop_planner import evaluate_pune_rabi_plan
from utils.pdfexport import build_pdf
from utils.planting import (
    build_handoff_payload,
    build_planting_record,
    compute_temporal_planting_context,
    validate_monitoring_handoff,
)


PUNE_PARCEL_A = mapping(box(74.2000, 18.3000, 74.2020, 18.3020))  # ~4.68 ha rural Pune
PUNE_PARCEL_B = mapping(box(74.2050, 18.2950, 74.2076, 18.2974))  # ~7.30 ha rural Pune

MOCK_WEATHER = {
    "source": "Open-Meteo (Test Fixture)",
    "total_rainfall_mm": 6.0,
    "days": 14,
    "observations_count": 14,
}

RURAL_GROUND = {
    "is_non_agri": False,
    "agricultural_status": "unverified",
    "category": "Rural Geographic Context (Unverified Agricultural Parcel)",
    "reason": "Rural farmland test fixture.",
}


def _offline_patches():
    from contextlib import ExitStack
    stack = ExitStack()
    stack.enter_context(patch("utils.districts._reverse_geocode_district", return_value="Pune"))
    stack.enter_context(patch("agents.crop_agent.locate_district", return_value="Pune"))
    stack.enter_context(patch("utils.districts.detect_ground_context", return_value=RURAL_GROUND))
    stack.enter_context(patch("agents.crop_agent.detect_ground_context", return_value=RURAL_GROUND))
    stack.enter_context(patch("agents.reasoning_agent.get_recent_weather", return_value=MOCK_WEATHER))
    stack.enter_context(patch("utils.config.is_gemini_mock", return_value=True))
    return stack


def _make_clear_crop_fixture(acq_date_str: str, *, is_synthetic: bool = False, scene_id: str = "FIXTURE-S2") -> dict:
    h, w = 32, 32
    red = np.full((h, w), 0.08, dtype=np.float32)
    green = np.full((h, w), 0.11, dtype=np.float32)
    blue = np.full((h, w), 0.06, dtype=np.float32)
    nir = np.full((h, w), 0.42, dtype=np.float32)
    swir = np.full((h, w), 0.18, dtype=np.float32)
    rededge = np.full((h, w), 0.25, dtype=np.float32)
    scl = np.full((h, w), 4.0, dtype=np.float32)  # Clear vegetation
    data_mask = np.ones((h, w), dtype=np.float32)
    raster = np.stack([red, green, blue, nir, swir, rededge, scl, data_mask], axis=-1)
    return {
        "raster": raster,
        "cloud_cover": 2.0,
        "execution_mode": "labelled_fixture",
        "scene_meta": {
            "scene_id": f"{scene_id}-{acq_date_str}",
            "datetime": f"{acq_date_str}T05:43:53Z",
            "tile": "43QDA",
            "provider": "Labelled Sentinel-2 Fixture",
            "cloud_cover": 2.0,
            "is_synthetic": is_synthetic,
            "resolution_m": 10.0,
        },
        "seasonal_series": None,
        "seasonal_meta": None,
    }


def _make_cloudy_fixture(acq_date_str: str) -> dict:
    h, w = 32, 32
    raster = np.full((h, w, 8), 0.25, dtype=np.float32)
    raster[..., 6] = 9.0  # SCL cloud high probability across entire field
    raster[..., 7] = 1.0
    return {
        "raster": raster,
        "cloud_cover": 95.0,
        "execution_mode": "labelled_fixture",
        "scene_meta": {
            "scene_id": f"FIXTURE-CLOUD-{acq_date_str}",
            "datetime": f"{acq_date_str}T05:43:53Z",
            "tile": "43QDA",
            "provider": "Labelled Sentinel-2 Cloudy Fixture",
            "cloud_cover": 95.0,
            "is_synthetic": False,
            "resolution_m": 10.0,
        },
        "seasonal_series": None,
        "seasonal_meta": None,
    }


def _plan_oct_20(parcel: dict) -> dict:
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        return evaluate_pune_rabi_plan(
            parcel,
            sowing_date=date(2026, 10, 20),
            target_season="rabi",
            irrigation="assured_irrigation",
            varieties={"chickpea": "Chickpea-Vikas"},
            decision_date=date(2026, 10, 20),
        )


def test_explicit_confirmation_never_auto_created_and_separates_planned_vs_actual():
    plan_a = _plan_oct_20(PUNE_PARCEL_A)
    assert "planting_record" not in plan_a

    # Missing crop or missing date rejected
    with pytest.raises(ValueError, match="actual crop"):
        build_planting_record(plan_a, PUNE_PARCEL_A, actual_crop="", actual_sowing_date=date(2026, 10, 24))
    with pytest.raises(ValueError, match="sowing date"):
        build_planting_record(plan_a, PUNE_PARCEL_A, actual_crop="Chickpea (Gram)", actual_sowing_date=None)

    # Mismatched polygon rejected
    with pytest.raises(ValueError, match="mismatch"):
        build_planting_record(plan_a, PUNE_PARCEL_B, actual_crop="Chickpea (Gram)", actual_sowing_date=date(2026, 10, 24))

    # Actual crop & actual date may differ from planned; both stored separately
    rec1 = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Wheat",
        actual_sowing_date=date(2026, 10, 24),
        actual_variety="NI-5643",
    )
    assert rec1["field_id"] == plan_a["field_id"]
    assert rec1["actual_crop"] == "Wheat"
    assert rec1["actual_sowing_date"] == "2026-10-24"
    assert rec1["planned_context"]["planned_sowing_date"] == "2026-10-20"
    assert rec1["persistence"] == "session_state"

    # Repeated click / confirmation updates cleanly without mismatch
    rec2 = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date=date(2026, 10, 24),
        actual_variety="Chickpea-Vikas",
    )
    assert rec2["field_id"] == rec1["field_id"]
    assert rec2["actual_crop"] == "Chickpea (Gram)"


def test_handoff_revalidation_and_field_isolation():
    plan_a = _plan_oct_20(PUNE_PARCEL_A)
    plan_b = _plan_oct_20(PUNE_PARCEL_B)
    rec_a = build_planting_record(
        plan_a, PUNE_PARCEL_A, actual_crop="Chickpea (Gram)", actual_sowing_date=date(2026, 10, 24)
    )
    handoff = build_handoff_payload(plan_a, PUNE_PARCEL_A, rec_a)

    ok, msg, norm = validate_monitoring_handoff(handoff)
    assert ok is True and norm is not None
    assert norm["field_id"] == plan_a["field_id"]
    assert norm["area_ha"] == plan_a["area_ha"]
    assert "Farmer-reported" in msg

    # Switching to Field B rejects Field A's handoff
    ok_b, msg_b, _ = validate_monitoring_handoff(handoff, expected_field_id=plan_b["field_id"])
    assert ok_b is False
    assert "rejected" in msg_b.lower() or plan_b["field_id"] in msg_b

    # Incomplete record rejected cleanly
    bad_handoff = {**handoff, "planting_record": {**rec_a, "actual_sowing_date": ""}}
    ok_bad, msg_bad, _ = validate_monitoring_handoff(bad_handoff)
    assert ok_bad is False
    assert "incomplete" in msg_bad.lower()


def test_three_acquisitions_elapsed_days_and_withheld_classifier():
    plan_a = _plan_oct_20(PUNE_PARCEL_A)  # planned: 2026-10-20
    rec_a = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date=date(2026, 10, 24),  # actual: 2026-10-24
        actual_variety="Chickpea-Vikas",
    )

    with _offline_patches():
        # 1. 20 October: pre-sowing (-4 days), even with date_end = 2026-11-15
        res_oct20 = run_pipeline(
            PUNE_PARCEL_A,
            date_start=date(2026, 10, 15),
            date_end=date(2026, 11, 15),
            field_id=plan_a["field_id"],
            planting_record=rec_a,
            scene_fixture=_make_clear_crop_fixture("2026-10-20", is_synthetic=False),
        )
        # 2. 24 October: sowing date (0 days)
        res_oct24 = run_pipeline(
            PUNE_PARCEL_A,
            date_start=date(2026, 10, 20),
            date_end=date(2026, 11, 15),
            field_id=plan_a["field_id"],
            planting_record=rec_a,
            scene_fixture=_make_clear_crop_fixture("2026-10-24", is_synthetic=False),
        )
        # 3. 3 November: +10 days even with date_end = 2026-11-20 & planned = 2026-10-20
        res_nov03 = run_pipeline(
            PUNE_PARCEL_A,
            date_start=date(2026, 10, 20),
            date_end=date(2026, 11, 20),
            field_id=plan_a["field_id"],
            planting_record=rec_a,
            scene_fixture=_make_clear_crop_fixture("2026-11-03", is_synthetic=False),
        )

    assert res_oct20["temporal_context"]["days_since_sowing"] == -4
    assert res_oct20["temporal_context"]["temporal_phase"] == "pre_sowing_history"
    assert res_oct20["temporal_context"]["acquisition_date"] == "2026-10-20"
    assert "pre-sowing" in res_oct20["diagnosis"].lower()

    assert res_oct24["temporal_context"]["days_since_sowing"] == 0
    assert res_oct24["temporal_context"]["temporal_phase"] == "sowing_date_baseline"
    assert "0 days" in res_oct24["diagnosis"].lower()

    assert res_nov03["temporal_context"]["days_since_sowing"] == 10
    assert res_nov03["temporal_context"]["temporal_phase"] == "post_sowing_canopy_window"

    # Farmer-reported chickpea must NOT leak into satellite species score or override withheld ranking
    for res in (res_oct20, res_oct24, res_nov03):
        assert res["crop_type"] == "uncertain"
        assert res["crop_scores"] == {}
        assert res["crop_confidence"] is None
        assert res["phenology_provenance"]["crop_ranking_withheld"] is True
        assert res["report_validation"]["is_valid"] is True
        assert res["monitoring_summary"]["has_planting_record"] is True
        assert res["monitoring_summary"]["farmer_reported_crop"] == "Chickpea (Gram)"
        assert res["monitoring_summary"]["farmer_reported_sowing_date"] == "2026-10-24"
        assert "elapsed days since sowing alone do not establish a biological growth stage" in res["monitoring_summary"]["q3_conclusion"].lower()
        assert "Farmer-reported" in res["report_markdown"]

    # PDF export preserves field_id, actual sowing date, acquisition date, and evidence labels
    pdf_bytes = build_pdf(
        res_nov03["report_markdown"],
        {
            "district": f"Pune ({res_nov03['field_id']})",
            "season": res_nov03["season"],
            "crop_type": "Surface Assessment",
            "generated_at": "2026-12-01 01:00",
        },
    )
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pdf_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    assert res_nov03["field_id"] in pdf_text
    assert "2026-10-24" in pdf_text
    assert "2026-11-03" in pdf_text
    assert "+10 days" in pdf_text
    assert "Farmer-reported" in pdf_text


def test_insufficient_clear_imagery_retains_planting_record():
    plan_a = _plan_oct_20(PUNE_PARCEL_A)
    rec_a = build_planting_record(
        plan_a, PUNE_PARCEL_A, actual_crop="Chickpea (Gram)", actual_sowing_date=date(2026, 10, 24)
    )
    with _offline_patches():
        res_cloudy = run_pipeline(
            PUNE_PARCEL_A,
            date_start=date(2026, 10, 28),
            date_end=date(2026, 11, 3),
            field_id=plan_a["field_id"],
            planting_record=rec_a,
            scene_fixture=_make_cloudy_fixture("2026-11-03"),
        )

    assert res_cloudy["imagery_status"] == "insufficient_clear_imagery"
    assert res_cloudy["planting_record"]["field_id"] == plan_a["field_id"]
    assert res_cloudy["temporal_context"]["days_since_sowing"] is None
    assert res_cloudy["monitoring_summary"]["farmer_reported_crop"] == "Chickpea (Gram)"
    assert "retained unchanged" in res_cloudy["monitoring_summary"]["q3_conclusion"].lower()
    assert res_cloudy["report_validation"]["is_valid"] is True


def test_cross_field_strip_and_direct_monitoring_without_planting_record():
    plan_a = _plan_oct_20(PUNE_PARCEL_A)
    rec_a = build_planting_record(
        plan_a, PUNE_PARCEL_A, actual_crop="Chickpea (Gram)", actual_sowing_date=date(2026, 10, 24)
    )

    with _offline_patches():
        # Mismatched planting record (Field A record passed for Field B) must be stripped
        res_switch = run_pipeline(
            PUNE_PARCEL_B,
            date_start=date(2026, 10, 25),
            date_end=date(2026, 11, 3),
            planting_record=rec_a,
            force_mock=True,
        )
        # Standalone direct monitoring run with no planting record
        res_direct = run_pipeline(
            PUNE_PARCEL_B,
            date_start=date(2026, 10, 25),
            date_end=date(2026, 11, 3),
            force_mock=True,
        )

    assert res_switch["planting_record"] is None
    assert res_switch["monitoring_summary"]["has_planting_record"] is False
    assert res_direct["planting_record"] is None
    assert res_direct["monitoring_summary"]["has_planting_record"] is False
    assert "standalone" in res_direct["monitoring_summary"]["q1_farmer_reported"].lower()
    assert res_direct["temporal_context"] is None
