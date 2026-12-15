"""
Milestone 9 Regression Tests: Saved Fields, Private Workspace Persistence & Three-Date Clarity
----------------------------------------------------------------------------------------------
Verifies:
1. Explicit save action ("Save field for later") with a short field name saves canonical field_id,
   validated geometry, farmer-reported crop/variety, actual sowing date, and planned context
   into an explicitly private local workspace (never exposed via any global shared list).
2. Returning in a fresh session (manual workspace key entry) restores saved fields and
   hands off into "Monitor this field" or "Open in Planner" without redrawing.
3. Multiple saved fields (Field A & Field B), second later planting on the same field (distinct
   planting_id on same field_id), repeated-save idempotency (updates without duplicating),
   portable JSON export/import round-trip, and clear-selection safety (screen clears, disk stays).
4. Three distinct dates kept strictly separated:
   - actual_sowing_date (e.g. 2026-10-24)
   - primary_acquisition_date (e.g. 2026-10-25 lowest-cloud primary raster scene)
   - latest_real_observed_acquisition_date (e.g. 2026-11-04 eligible real seasonal scene)
   Synthetic/mock runs never populate latest_real_observed_acquisition_date.
5. Immutable per-run imagery assessments kept separate from planting records and isolated from
   the repository's data/history.json via AGRISENSE_DATA_DIR.
6. End-to-end Streamlit AppTest verification covering save, fresh-session restore, privacy
   isolation, monitor handoff, clear selection, and assessment logging.
"""
import io
import os
from datetime import date
from unittest.mock import patch

import numpy as np
import pdfplumber
import pytest
from shapely.geometry import box, mapping
from streamlit.testing.v1 import AppTest

from agents.graph import run_pipeline
from utils.crop_planner import evaluate_pune_rabi_plan
from utils.field_store import (
    compute_planting_id,
    delete_saved_planting,
    generate_private_workspace_key,
    list_saved_plantings,
    list_workspace_assessments,
    normalize_workspace_key,
    parse_imported_planting,
    save_assessment_to_workspace,
    save_planting_to_workspace,
    serialize_planting_export,
)
from utils.history import HISTORY_PATH as DEFAULT_HISTORY_PATH, get_history_path, load_history, save_run
from utils.pdfexport import build_pdf
from utils.planting import (
    build_handoff_payload,
    build_monitoring_summary,
    build_planting_record,
    validate_monitoring_handoff,
)


PUNE_PARCEL_A = mapping(box(74.2000, 18.3000, 74.2020, 18.3020))
PUNE_PARCEL_B = mapping(box(74.2050, 18.2950, 74.2076, 18.2974))

MOCK_WEATHER = {
    "source": "Open-Meteo (Test Fixture)",
    "total_rainfall_mm": 4.0,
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


def _make_primary_with_newer_seasonal_fixture() -> dict:
    """Primary scene 2026-10-25 (lowest cloud) + eligible seasonal pass 2026-11-04."""
    h, w = 32, 32
    red = np.full((h, w), 0.08, dtype=np.float32)
    green = np.full((h, w), 0.11, dtype=np.float32)
    blue = np.full((h, w), 0.06, dtype=np.float32)
    nir = np.full((h, w), 0.44, dtype=np.float32)
    swir = np.full((h, w), 0.17, dtype=np.float32)
    rededge = np.full((h, w), 0.27, dtype=np.float32)
    scl = np.full((h, w), 4.0, dtype=np.float32)
    data_mask = np.ones((h, w), dtype=np.float32)
    raster = np.stack([red, green, blue, nir, swir, rededge, scl, data_mask], axis=-1)
    seasonal_series = [
        {
            "date": "2026-10-25",
            "scene_id": "S2A_43QDC_20261025_0_L2A",
            "tile": "43QDC",
            "cloud_cover_pct": 1.2,
            "usable_pixel_pct": 100.0,
            "valid_pixel_pct": 100.0,
            "mean_ndvi": 0.45,
            "mean_ndmi": 0.21,
            "mean_ndre": 0.29,
            "canopy_ndvi": 0.46,
            "eligible_for_crop_scoring": True,
        },
        {
            "date": "2026-10-30",
            "scene_id": "S2B_43QDC_20261030_0_L2A",
            "tile": "43QDC",
            "cloud_cover_pct": 4.5,
            "usable_pixel_pct": 100.0,
            "valid_pixel_pct": 100.0,
            "mean_ndvi": 0.51,
            "mean_ndmi": 0.24,
            "mean_ndre": 0.33,
            "canopy_ndvi": 0.52,
            "eligible_for_crop_scoring": True,
        },
        {
            "date": "2026-11-04",
            "scene_id": "S2A_43QDC_20261104_0_L2A",
            "tile": "43QDC",
            "cloud_cover_pct": 7.8,
            "usable_pixel_pct": 98.4,
            "valid_pixel_pct": 98.4,
            "mean_ndvi": 0.58,
            "mean_ndmi": 0.27,
            "mean_ndre": 0.36,
            "canopy_ndvi": 0.59,
            "eligible_for_crop_scoring": True,
        },
    ]
    return {
        "raster": raster,
        "cloud_cover": 1.2,
        "execution_mode": "labelled_fixture",
        "scene_meta": {
            "scene_id": "S2A_43QDC_20261025_0_L2A",
            "datetime": "2026-10-25T05:43:51Z",
            "tile": "43QDC",
            "provider": "AWS Earth Search (Copernicus Sentinel-2 L2A COGs)",
            "cloud_cover": 1.2,
            "is_synthetic": False,
            "resolution_m": 10.0,
        },
        "seasonal_series": seasonal_series,
        "seasonal_meta": {
            "provider": "AWS Earth Search STAC",
            "total_scenes_found": 3,
            "scenes_retained": 3,
        },
    }


def _make_plan(poly, sowing_date_str="2026-10-20"):
    return evaluate_pune_rabi_plan(
        polygon_geojson=poly,
        sowing_date=date.fromisoformat(sowing_date_str),
        target_season="rabi",
        irrigation="Assured irrigation",
        decision_date=date(2026, 10, 15),
    )


def test_saved_field_roundtrip_multi_field_multi_planting_and_privacy(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))

    # Team history path must never be written to
    assert str(get_history_path()).startswith(str(tmp_path))
    assert os.path.abspath(get_history_path()) != os.path.abspath(DEFAULT_HISTORY_PATH)
    save_run({"field_id": "FLD-ISOLATION", "diagnosis": "test"})
    assert len(load_history()) == 1

    ws_a = generate_private_workspace_key()
    ws_b = "farmer-other-ws-99"
    assert normalize_workspace_key("  My Demo Key!  ") is None
    assert normalize_workspace_key(ws_a) == ws_a

    # Save Field A (Chickpea, actual sowing 2026-10-24)
    with _offline_patches():
        plan_a = _make_plan(PUNE_PARCEL_A, "2026-10-20")
        plan_b = _make_plan(PUNE_PARCEL_B, "2026-11-15")

    rec_a1 = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date="2026-10-24",
        actual_variety="Vikas",
    )
    saved_a1, act_a1 = save_planting_to_workspace(ws_a, rec_a1, field_name="Field A Chickpea")
    assert act_a1 == "created"
    assert saved_a1["planting_id"].startswith("PLT-")
    assert saved_a1["field_name"] == "Field A Chickpea"
    assert saved_a1["storage_scope"] == "private_local_workspace"

    # Privacy isolation: Workspace B sees zero fields from Workspace A
    assert list_saved_plantings(ws_b) == []
    assert list_saved_plantings("") == []

    # Save Field B
    rec_b = build_planting_record(
        plan_b,
        PUNE_PARCEL_B,
        actual_crop="Wheat",
        actual_sowing_date="2026-11-18",
    )
    saved_b, act_b = save_planting_to_workspace(ws_a, rec_b, field_name="Field B Wheat")
    assert act_b == "created"
    assert saved_b["field_id"] != saved_a1["field_id"]

    # Save a second planting on Field A (same field_id, different sowing/crop -> distinct planting_id)
    # Pass explicit test clock date(2026, 12, 15) to simulate confirming a later December sowing cleanly.
    rec_a2 = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Wheat",
        actual_sowing_date="2026-12-10",
        actual_variety="NIAW-301",
        current_date=date(2026, 12, 15),
    )
    saved_a2, act_a2 = save_planting_to_workspace(ws_a, rec_a2, field_name="Field A Late Wheat")
    assert act_a2 == "created"
    assert saved_a2["field_id"] == saved_a1["field_id"]
    assert saved_a2["planting_id"] != saved_a1["planting_id"]

    # Repeated save of identical Field A planting updates idempotently without duplicating
    saved_a1_dup, act_a1_dup = save_planting_to_workspace(ws_a, rec_a1, field_name="Field A Chickpea Renamed")
    assert act_a1_dup == "updated"
    assert saved_a1_dup["planting_id"] == saved_a1["planting_id"]

    loaded_a = list_saved_plantings(ws_a)
    assert len(loaded_a) == 3
    by_pid = {r["planting_id"]: r for r in loaded_a}
    assert by_pid[saved_a1["planting_id"]]["field_name"] == "Field A Chickpea Renamed"
    assert by_pid[saved_a2["planting_id"]]["actual_sowing_date"] == "2026-12-10"

    # Recover in "fresh session" straight from saved record (plan=None) without redrawing
    payload = build_handoff_payload(None, by_pid[saved_a1["planting_id"]]["polygon_geojson"], by_pid[saved_a1["planting_id"]])
    ok, msg, val_h = validate_monitoring_handoff(payload)
    assert ok, msg
    assert val_h["field_id"] == plan_a["field_id"]
    assert val_h["planting_record"]["actual_crop"] == "Chickpea (Gram)"
    assert val_h["planting_record"]["actual_sowing_date"] == "2026-10-24"
    assert val_h["planting_record"]["planned_context"]["planned_sowing_date"] == "2026-10-20"
    assert val_h["planting_record"]["planting_id"] == saved_a1["planting_id"]

    # Portable JSON export / import round-trip & invalid rejection
    raw_json = serialize_planting_export(by_pid[saved_b["planting_id"]])
    imported = parse_imported_planting(raw_json)
    assert imported["field_id"] == saved_b["field_id"]
    assert imported["actual_sowing_date"] == "2026-11-18"
    assert (
        compute_planting_id(
            imported["field_id"],
            imported["actual_crop"],
            imported["actual_sowing_date"],
            imported.get("actual_variety"),
        )
        == saved_b["planting_id"]
    )
    with pytest.raises(ValueError):
        parse_imported_planting('{"record_type": "wrong"}')

    # Deleting one planting keeps the other plantings intact
    assert delete_saved_planting(ws_a, saved_b["planting_id"]) is True
    assert len(list_saved_plantings(ws_a)) == 2


def test_three_distinct_dates_and_immutable_assessments(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    ws_key = "ws-three-dates-01"

    with _offline_patches():
        plan_a = _make_plan(PUNE_PARCEL_A, "2026-10-20")

    rec_a = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date="2026-10-24",
        actual_variety="Vikas",
    )
    saved_a, _ = save_planting_to_workspace(ws_key, rec_a, field_name="Pune Chickpea Plot")

    # 1. Synthetic / mock run MUST NOT invent a latest real observed acquisition date
    with _offline_patches():
        res_mock = run_pipeline(
            saved_a["polygon_geojson"],
            date(2026, 10, 20),
            date(2026, 11, 5),
            imagery_provider="earth_search",
            force_mock=True,
            field_id=saved_a["field_id"],
            planting_record=saved_a,
        )
    tc_mock = res_mock["temporal_context"]
    ms_mock = res_mock["monitoring_summary"]
    assert tc_mock["actual_sowing_date"] == "2026-10-24"
    assert tc_mock["primary_acquisition_date"] == "2026-11-05"
    assert tc_mock["latest_real_observed_acquisition_date"] is None
    assert ms_mock["latest_real_observed_acquisition_date"] is None
    assert "Unavailable (synthetic" in res_mock["report_markdown"]

    a_mock = save_assessment_to_workspace(ws_key, res_mock, field_name=saved_a["field_name"])

    # 2. Live fixture where primary scene = 2026-10-25 and newer eligible seasonal = 2026-11-04
    fixture_multi = _make_primary_with_newer_seasonal_fixture()
    with _offline_patches():
        res_live = run_pipeline(
            saved_a["polygon_geojson"],
            date(2026, 10, 15),
            date(2026, 11, 5),
            imagery_provider="earth_search",
            force_mock=False,
            fetch_seasonal_series=True,
            field_id=saved_a["field_id"],
            planting_record=saved_a,
            scene_fixture=fixture_multi,
        )

    tc = res_live["temporal_context"]
    ms = res_live["monitoring_summary"]
    assert tc["actual_sowing_date"] == "2026-10-24"
    assert tc["primary_acquisition_date"] == "2026-10-25"
    assert tc["primary_scene_id"] == "S2A_43QDC_20261025_0_L2A"
    assert tc["primary_days_since_sowing"] == 1
    assert tc["latest_real_observed_acquisition_date"] == "2026-11-04"
    assert tc["latest_real_observed_scene_id"] == "S2A_43QDC_20261104_0_L2A"
    assert tc["latest_real_days_since_sowing"] == 11
    assert tc["primary_is_older_than_latest_seasonal"] is True

    assert ms["farmer_reported_sowing_date"] == "2026-10-24"
    assert ms["primary_acquisition_date"] == "2026-10-25"
    assert ms["latest_real_observed_acquisition_date"] == "2026-11-04"

    # Markdown and PDF must both carry the three separate dates unambiguously & no workspace keys
    md_text = res_live["report_markdown"]
    assert ws_key not in md_text
    assert "2026-10-24" in md_text
    assert "2026-10-25" in md_text
    assert "2026-11-04" in md_text
    assert "Sown on:" in md_text
    assert "Image used for this assessment:" in md_text
    assert "Latest clear observation retrieved:" in md_text
    assert tc["latest_real_passed_quality_checks"] is True

    pdf_bytes = build_pdf(
        md_text,
        {
            "district": f"Pune ({saved_a['field_id']})",
            "season": "rabi",
            "crop_type": "Chickpea (Farmer-reported)",
            "generated_at": "2026-12-01 02:30",
        },
    )
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pdf_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert ws_key not in pdf_text
    assert "2026-10-24" in pdf_text
    assert "2026-10-25" in pdf_text
    assert "2026-11-04" in pdf_text
    assert "Sown on" in pdf_text
    assert "Image used for this assessment" in pdf_text
    assert "Latest clear observation retrieved" in pdf_text

    a_live = save_assessment_to_workspace(ws_key, res_live, field_name=saved_a["field_name"])

    # Assessments must be immutable and append-only; first assessment unaffected by second
    assessments = list_workspace_assessments(ws_key, planting_id=saved_a["planting_id"])
    assert len(assessments) == 2
    assert assessments[0]["assessment_id"] == a_mock["assessment_id"]
    assert assessments[0]["latest_real_observed_acquisition_date"] is None
    assert assessments[1]["assessment_id"] == a_live["assessment_id"]
    assert assessments[1]["primary_acquisition_date"] == "2026-10-25"
    assert assessments[1]["latest_real_observed_acquisition_date"] == "2026-11-04"

    # Planting record itself stays unchanged
    saved_after = list_saved_plantings(ws_key)
    assert len(saved_after) == 1
    assert saved_after[0]["actual_sowing_date"] == "2026-10-24"


def test_apptest_save_fresh_session_restore_privacy_and_monitor(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGRISENSE_TEMPLATE_REPORT_ONLY", "1")
    ws_test = "ws-apptest-pune-01"

    with _offline_patches():
        # Session 1: Plan next crop (Baramati preset in Pune) -> Record what I sowed -> Save field for later
        at1 = AppTest.from_file("../app.py", default_timeout=45)
        at1.run()
        assert not at1.exception

        wf_radio = next(r for r in at1.radio if r.label == "Workflow")
        wf_radio.set_value("Plan a crop").run()
        assert not at1.exception

        next(r for r in at1.radio if r.label == "Field selection method").set_value("Quick regional preset").run()
        next(s for s in at1.selectbox if s.label == "Select preset location").set_value("Pune (Baramati)").run()
        next(b for b in at1.button if b.label == "Demo: Try Pune 20 Oct Rabi example").click().run()
        next(s for s in at1.selectbox if s.label == "Actual crop planted").set_value("Chickpea (Gram)").run()
        next(d for d in at1.date_input if d.label == "Actual sowing date").set_value(date(2026, 10, 24)).run()
        next(t for t in at1.text_input if t.label == "Actual variety planted (optional)").set_value("Vikas").run()
        next(b for b in at1.button if b.label == "Confirm planting record").click().run()
        assert not at1.exception

        # Should warn session-only before saving
        assert any("Session-only" in c.value for c in at1.caption)

        next(t for t in at1.text_input if t.label == "Short field name").set_value("Baramati Chickpea Plot 1").run()
        next(t for t in at1.text_input if t.label.startswith("Private workspace key")).set_value(ws_test).run()
        next(b for b in at1.button if b.label == "💾 Save field for later").click().run()
        assert not at1.exception

        assert len(list_saved_plantings(ws_test)) == 1

        # Fresh Session 2: Simulate browser restart in a completely different workspace -> zero shared exposure
        at_other = AppTest.from_file("../app.py", default_timeout=45)
        at_other.query_params["ws"] = ws_test  # Legacy URLs must never unlock a workspace.
        at_other.run()
        next(r for r in at_other.radio if r.label == "Workflow").set_value("My fields").run()
        assert not any("Baramati Chickpea Plot 1" in m.value for m in at_other.markdown)

        assert "ws" not in at_other.query_params
        assert not at_other.session_state["active_workspace_key"]
        assert "ws" not in at1.query_params

        # Fresh Session 3: Enter the key explicitly.
        at2 = AppTest.from_file("../app.py", default_timeout=45)
        at2.run()
        next(r for r in at2.radio if r.label == "Workflow").set_value("My fields").run()
        at2.text_input(key="myfields_ws_input").set_value(ws_test)
        at2.button(key="btn_open_ws").click().run()
        assert "ws" not in at2.query_params
        assert not at2.exception
        assert any("Baramati Chickpea Plot 1" in m.value for m in at2.markdown)
        # Ordinary My fields cards must keep workspace key out of visible markdown
        assert not any(ws_test in m.value for m in at2.markdown)

        # Launch Monitor this field directly from My fields without redrawing
        next(b for b in at2.button if b.label == "🛰️ Monitor this field").click().run()
        assert not at2.exception
        assert next(r for r in at2.radio if r.label == "Workflow").value == "Monitor a field"
        assert at2.session_state["active_monitoring_field"] is not None

        # Run Synthetic Raster monitoring on restored parcel
        next(s for s in at2.selectbox if s.label == "Imagery Provider").set_value("Synthetic Raster (Mock Mode)").run()
        run_btn = next(b for b in at2.button if b.label.startswith("Run analysis on confirmed field"))
        run_btn.click().run()
        assert not at2.exception

        assert any("What did we learn about this field?" in s.value for s in at2.subheader)
        assert any("Sown on:" in m.value for m in at2.markdown)
        assert any("Image used for this assessment:" in m.value for m in at2.markdown)
        assert any("Latest real observation retrieved:" in m.value for m in at2.markdown)
        assert not any(ws_test in m.value for m in at2.markdown)
        assessments = list_workspace_assessments(ws_test)
        assert len(assessments) == 1
        assert assessments[0]["actual_sowing_date"] == "2026-10-24"
        assert assessments[0]["latest_real_observed_acquisition_date"] is None

        # Clear selected field -> screen clears, workspace record stays on disk
        next(b for b in at2.button if b.label == "Clear selected field").click().run()
        assert not at2.exception
        assert "active_monitoring_field" not in at2.session_state
        assert "last_results" not in at2.session_state
        assert len(list_saved_plantings(ws_test)) == 1
