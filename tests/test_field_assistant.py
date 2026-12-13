"""
Regression Tests for Bounded "Ask about this field" Assistant & Date Consistency
--------------------------------------------------------------------------------
Covers:
1. Question A ("What changes if I lose irrigation?") including changed Pune 20 Oct
   decisions and no-change scenario (2026-11-05 with Chickpea-Vikas), preserving
   original saved plan, planting, and assessment.
2. Question B ("Which image gave me this NDVI?") using primary NDVI 0.458
   (2026-10-25, S2B_43QDA_20261025_0_L2A) plus newer observation (2026-11-04)
   both with recorded NDVI and missing NDVI, plus unavailable assessment,
   synthetic mock imagery, live-fallback, and insufficient clear imagery.
3. Question C ("Why is chickpea guidance insufficient?") covering blank CRIDA
   calendar entry, unknown variety (1 follow-up), uncovered variety (0 follow-up),
   baseline-only toggle, and source conflict (Wheat NI-5643 on 2026-10-20).
4. Bounded tool validation, fake ID rejection, reproducible model-fixture routing
   (valid, malformed JSON, invalid tool, model failure), and unresolvable question.
5. Date consistency guards: future actual sowing rejected in confirmation,
   AGRISENSE_TEST_CURRENT_DATE test clock, and existing inconsistent saved records
   preserved and flagged for correction.
6. End-to-end Streamlit AppTest: offline buttons in Plan & Monitor, future date
   rejection, My fields inconsistent record fix, and Field A -> Field B clearing
   after a follow-up question.
"""
from contextlib import ExitStack
from datetime import date
from unittest.mock import patch

import numpy as np
import pytest
from shapely.geometry import box, mapping
from streamlit.testing.v1 import AppTest

from utils.crop_planner import evaluate_pune_rabi_plan
from utils.field_assistant import (
    ALLOWED_TOOLS,
    answer_field_question,
    compare_planning_scenarios,
    explain_crop_decision,
    inspect_assessment,
    validate_tool_request,
)
from utils.field_store import (
    generate_private_workspace_key,
    list_saved_plantings,
    save_assessment_to_workspace,
    save_planting_to_workspace,
)
from utils.planting import (
    build_monitoring_summary,
    build_planting_record,
    get_app_current_date,
    validate_saved_planting_consistency,
)


PUNE_PARCEL_A = mapping(box(74.495, 18.148, 74.505, 18.158))
PUNE_PARCEL_B = mapping(box(74.520, 18.170, 74.530, 18.180))

RURAL_GROUND = {
    "status": "rural_or_agricultural",
    "is_non_crop_urban": False,
    "reason": "Rural farmland test fixture.",
}
MOCK_WEATHER = {"summary": "Dry post-monsoon week."}


def _offline_patches(drawn_parcel=PUNE_PARCEL_A):
    stack = ExitStack()
    stack.enter_context(patch("utils.districts._reverse_geocode_district", return_value="Pune"))
    stack.enter_context(patch("agents.crop_agent.locate_district", return_value="Pune"))
    stack.enter_context(patch("utils.districts.detect_ground_context", return_value=RURAL_GROUND))
    stack.enter_context(patch("agents.crop_agent.detect_ground_context", return_value=RURAL_GROUND))
    stack.enter_context(patch("agents.reasoning_agent.get_recent_weather", return_value=MOCK_WEATHER))
    stack.enter_context(patch("utils.config.is_gemini_mock", return_value=True))
    if drawn_parcel is not None:
        stack.enter_context(
            patch(
                "streamlit_folium.st_folium",
                return_value={"all_drawings": [{"geometry": drawn_parcel}]},
            )
        )
    return stack


def _make_plan(
    parcel=PUNE_PARCEL_A,
    sowing_date=date(2026, 10, 20),
    irrigation="Assured irrigation",
    varieties=None,
    baseline_only=False,
):
    plan = evaluate_pune_rabi_plan(
        polygon_geojson=parcel,
        sowing_date=sowing_date,
        target_season="rabi",
        irrigation=irrigation,
        decision_date=date(2026, 10, 15),
        baseline_calendar_only=baseline_only,
        varieties=varieties or {"rabi_jowar": "Unknown", "chickpea": "Unknown", "wheat": "Unknown"},
        field_label="Pune Parcel",
    )
    plan["polygon_geojson"] = parcel
    return plan


def _make_real_assessment_result(
    *,
    parcel=PUNE_PARCEL_A,
    include_newer_obs=True,
    newer_ndvi=0.512,
    execution_mode="live",
    imagery_status="clear",
    ndvi_val=0.458,
):
    ndvi_arr = None if ndvi_val is None else np.full((8, 8), float(ndvi_val), dtype=np.float32)
    seasonal = [
        {
            "date": "2026-10-25",
            "scene_id": "S2B_43QDA_20261025_0_L2A",
            "cloud_cover_pct": 5.0,
            "usable_pixel_pct": 94.2,
            "mean_ndvi": 0.458,
            "passed_quality_checks": True,
        }
    ]
    if include_newer_obs:
        seasonal.append(
            {
                "date": "2026-11-04",
                "scene_id": "S2B_43QDA_20261104_0_L2A",
                "cloud_cover_pct": 12.0,
                "usable_pixel_pct": 88.5,
                "mean_ndvi": newer_ndvi,
                "passed_quality_checks": True,
            }
        )
    res = {
        "field_id": "FLD-TESTPUNE1",
        "polygon_geojson": parcel,
        "district": "Pune",
        "season": "rabi",
        "ndvi": ndvi_arr,
        "valid_pixels_pct": 94.2 if ndvi_val is not None else 0.0,
        "cloud_cover_pct": 5.0,
        "imagery_status": imagery_status,
        "diagnosis": "Healthy crop establishment",
        "risk_level": "low",
        "crop_type": "gram",
        "crop_decision_status": "classified" if imagery_status != "insufficient_clear_imagery" else "unavailable",
        "surface_fractions": {"vegetation": 0.62, "bare_surface": 0.38, "water_surface": 0.0},
        "quality_metrics": {
            "aoi_pixels": 1000,
            "crop_usable_pixels": 942 if ndvi_val is not None else 20,
            "crop_usable_pixel_pct": 94.2 if ndvi_val is not None else 2.0,
        },
        "planting_record": {
            "field_id": "FLD-TESTPUNE1",
            "planting_id": "PLT-TEST123",
            "actual_crop": "Chickpea (Gram)",
            "actual_sowing_date": "2026-10-20",
        },
        "provenance": {
            "provider": "Copernicus Sentinel-2 L2A via AWS Earth Search",
            "execution_mode": execution_mode,
            "is_synthetic_imagery": execution_mode != "live",
            "scene_id": "S2B_43QDA_20261025_0_L2A",
            "acquisition_date": "2026-10-25T05:43:51Z" if execution_mode != "mock" else None,
            "report_source": "template-only",
        },
        "seasonal_series": seasonal if execution_mode == "live" else [],
    }
    res["monitoring_summary"] = build_monitoring_summary(res)
    return res


def test_question_a_pune_oct20_irrigation_loss_and_preview_preservation():
    plan = _make_plan(sowing_date=date(2026, 10, 20), irrigation="Assured irrigation")
    orig_irr = plan["irrigation"]
    orig_jowar = plan["candidates"][0]["status"]

    out = compare_planning_scenarios(plan, polygon_geojson=PUNE_PARCEL_A, target_irrigation="rainfed")
    assert out["status"] == "ok"
    assert out["is_preview"] is True
    changed_keys = {c["crop_key"]: c for c in out["changed_crops"]}
    assert "rabi_jowar" in changed_keys
    assert changed_keys["rabi_jowar"]["current_status"] == "Fits the documented sowing window"
    assert changed_keys["rabi_jowar"]["proposed_status"] == "Outside the documented window"
    assert "CRIDA-PUNE-1.12-SORGHUM-IRRIGATED" in changed_keys["rabi_jowar"]["rule_ids"]
    assert "CRIDA-PUNE-1.12-SORGHUM-RAINFED" in changed_keys["rabi_jowar"]["rule_ids"]
    assert "chickpea" in changed_keys
    assert changed_keys["chickpea"]["current_status"] == "Insufficient guidance"
    assert changed_keys["chickpea"]["proposed_status"] == "Fits the documented sowing window"
    assert "wheat" not in changed_keys
    # Active plan was never mutated by the preview
    assert plan["irrigation"] == orig_irr
    assert plan["candidates"][0]["status"] == orig_jowar


def test_question_a_no_change_nov20_with_chickpea_vikas():
    plan = _make_plan(
        sowing_date=date(2026, 11, 20),
        irrigation="Assured irrigation",
        varieties={"rabi_jowar": "Unknown", "chickpea": "Chickpea-Vikas", "wheat": "Unknown"},
    )
    out = compare_planning_scenarios(plan, polygon_geojson=PUNE_PARCEL_A, target_irrigation="rainfed")
    assert out["status"] == "ok"
    assert out["changed_crops"] == []
    assert "no evaluated crop status changes" in out["summary_text"].lower()


def test_question_b_ndvi_0458_and_newer_observation_separation(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    res_with_newer = _make_real_assessment_result(include_newer_obs=True, newer_ndvi=0.512)

    out_primary = inspect_assessment(res_with_newer, include_newer_ndvi=False)
    assert out_primary["status"] == "ok"
    assert out_primary["primary_acquisition_date"] == "2026-10-25"
    assert out_primary["primary_scene_id"] == "S2B_43QDA_20261025_0_L2A"
    assert out_primary["primary_mean_ndvi"] == pytest.approx(0.458, abs=1e-3)
    assert out_primary["usable_coverage_pct"] == pytest.approx(94.2, abs=0.1)
    assert out_primary["primary_is_older_than_latest_seasonal"] is True
    assert out_primary["newer_scene_mean_ndvi"] == pytest.approx(0.512, abs=1e-3)
    # Primary answer keeps 0.458 for 2026-10-25 and does not substitute 0.512
    assert "0.458" in out_primary["summary_text"]
    assert "0.512" not in out_primary["summary_text"]

    out_newer = inspect_assessment(res_with_newer, include_newer_ndvi=True)
    assert "0.458" in out_newer["summary_text"]
    assert "0.512" in out_newer["summary_text"]
    assert "2026-11-04" in out_newer["summary_text"]

    # Missing newer NDVI case
    res_missing_newer = _make_real_assessment_result(include_newer_obs=True, newer_ndvi=None)
    out_missing = inspect_assessment(res_missing_newer, include_newer_ndvi=True)
    assert "unavailable" in out_missing["summary_text"].lower()

    # Saved workspace assessment preserves seasonal_series for newer NDVI lookup
    ws = generate_private_workspace_key()
    saved_a = save_assessment_to_workspace(ws, res_with_newer)
    out_saved = inspect_assessment(None, saved_assessment=saved_a, include_newer_ndvi=True)
    assert out_saved["primary_mean_ndvi"] == pytest.approx(0.458, abs=1e-3)
    assert "0.512" in out_saved["summary_text"]


def test_question_b_unavailable_synthetic_fallback_and_insufficient_imagery():
    out_none = inspect_assessment(None, saved_assessment=None)
    assert out_none["status"] == "unavailable"
    assert "no satellite assessment" in out_none["summary_text"].lower()

    res_mock = _make_real_assessment_result(execution_mode="mock")
    out_mock = inspect_assessment(res_mock)
    assert "synthetic" in out_mock["summary_text"].lower()

    res_fb = _make_real_assessment_result(execution_mode="live_fallback_to_mock")
    out_fb = inspect_assessment(res_fb)
    assert "fallback" in out_fb["summary_text"].lower()

    res_cloudy = _make_real_assessment_result(imagery_status="insufficient_clear_imagery", ndvi_val=None)
    out_cloudy = inspect_assessment(res_cloudy)
    assert out_cloudy["status"] == "insufficient_clear_imagery"
    assert "insufficient" in out_cloudy["summary_text"].lower()


def test_question_c_chickpea_unknown_uncovered_baseline_only_and_wheat_conflict():
    # Unknown variety -> blank calendar cell + conditional MPKV rule + 1 follow-up
    plan_unk = _make_plan(sowing_date=date(2026, 10, 20), irrigation="Assured irrigation")
    out_unk = explain_crop_decision(plan_unk, crop_key="chickpea")
    assert out_unk["gap_cause"] == "blank_district_calendar_and_unknown_variety"
    assert "CRIDA-PUNE-1.12-CHICKPEA-IRRIGATED-BLANK" in out_unk["rule_ids"]
    assert "MPKV-CHICKPEA-IRRIGATED" in out_unk["rule_ids"]
    assert out_unk["followup_question"] is not None
    assert "Chickpea-Vikas" in out_unk["followup_question"]

    # Uncovered variety -> no useless follow-up
    plan_unlisted = _make_plan(
        sowing_date=date(2026, 10, 20),
        irrigation="Assured irrigation",
        varieties={"rabi_jowar": "Unknown", "chickpea": "Other / Unlisted variety", "wheat": "Unknown"},
    )
    out_unlisted = explain_crop_decision(plan_unlisted, crop_key="chickpea")
    assert out_unlisted["gap_cause"] == "blank_district_calendar_and_uncovered_variety"
    assert out_unlisted["followup_question"] is None
    assert "uncovered" in out_unlisted["summary_text"].lower()

    # Baseline-only mode must NOT leak MPKV variety rule
    plan_base = _make_plan(
        sowing_date=date(2026, 10, 20),
        irrigation="Assured irrigation",
        baseline_only=True,
    )
    out_base = explain_crop_decision(plan_base, crop_key="chickpea")
    assert out_base["gap_cause"] == "blank_district_calendar_baseline_only"
    assert "CRIDA-PUNE-1.12-CHICKPEA-IRRIGATED-BLANK" in out_base["rule_ids"]
    assert "MPKV-CHICKPEA-IRRIGATED" not in out_base["rule_ids"]
    assert out_base["followup_question"] is None

    # Source conflict ("Sources differ"): rainfed Chickpea-Vikas on 2026-10-25
    # (CRIDA rainfed 15 Oct - 15 Nov vs MPKV rainfed 20 Sep - 10 Oct)
    plan_conflict = _make_plan(
        sowing_date=date(2026, 10, 25),
        irrigation="Rainfed",
        varieties={"rabi_jowar": "Unknown", "chickpea": "Chickpea-Vikas", "wheat": "Unknown"},
    )
    out_conflict = explain_crop_decision(plan_conflict, crop_key="chickpea")
    assert out_conflict["gap_cause"] == "source_conflict"
    assert "sources differ" in out_conflict["summary_text"].lower()


def test_bounded_validation_model_fixtures_failure_and_out_of_scope():
    assert set(ALLOWED_TOOLS) == {
        "compare_planning_scenarios",
        "inspect_assessment",
        "explain_crop_decision",
    }
    assert validate_tool_request("delete_field", {})[0] is False
    assert validate_tool_request("compare_planning_scenarios", {"field_id": "FLD-SPOOF", "target_irrigation": "rainfed"})[0] is False
    assert validate_tool_request("explain_crop_decision", {"crop_key": "cotton"})[0] is False

    plan = _make_plan()
    res = _make_real_assessment_result()

    # 1. Valid model fixture routing + phrasing
    fx_valid = {
        "raw_route_text": '{"tool": "compare_planning_scenarios", "args": {"target_irrigation": "rainfed"}}',
        "phrase_text": "Verified fixture phrasing: Losing assured irrigation changes Rabi Jowar and Chickpea.",
    }
    r_fx = answer_field_question(
        "If water stops, what happens?",
        active_plan=plan,
        active_result=res,
        model_fixture=fx_valid,
    )
    assert r_fx["resolved"] is True
    assert r_fx["tool_used"] == "compare_planning_scenarios"
    assert r_fx["model_succeeded"] is True
    assert "Model fixture" in r_fx["answer_source"]
    assert "Losing assured irrigation" in r_fx["answer_markdown"]

    # 2. Invalid tool from model degrades safely & leaves offline button path working
    fx_bad_tool = {"raw_route_text": '{"tool": "delete_field", "args": {}}'}
    r_bad = answer_field_question(
        "What changes if I lose irrigation?",
        active_plan=plan,
        model_fixture=fx_bad_tool,
    )
    assert r_bad["resolved"] is False
    assert r_bad["model_succeeded"] is False
    assert r_bad["tool_used"] is None
    assert "offline quick" in r_bad["answer_markdown"].lower()

    # Offline preset button works immediately even when model fails
    r_offline = answer_field_question(
        "What changes if I lose irrigation?",
        active_plan=plan,
        preset_action=("compare_planning_scenarios", {"target_irrigation": "rainfed"}),
        use_llm=False,
    )
    assert r_offline["resolved"] is True
    assert r_offline["tool_used"] == "compare_planning_scenarios"

    # 3. Malformed JSON / model exception degrades cleanly
    fx_err = {"raise_error": "rate limit 429"}
    r_err = answer_field_question(
        "Which image gave me this NDVI?",
        active_result=res,
        model_fixture=fx_err,
    )
    assert r_err["resolved"] is False
    assert r_err["model_succeeded"] is False
    assert "rate limit 429" in (r_err["model_error"] or "")

    # 4. Out-of-scope unresolvable question
    r_oos = answer_field_question(
        "What fungicide spray dose should I buy at the market?",
        active_plan=plan,
        active_result=res,
        use_llm=False,
    )
    assert r_oos["resolved"] is False
    assert r_oos["tool_used"] is None


def test_date_consistency_and_inconsistent_saved_records(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    plan = _make_plan()

    # Future actual sowing date rejected against active clock
    with pytest.raises(ValueError, match="cannot be in the future"):
        build_planting_record(
            plan,
            PUNE_PARCEL_A,
            actual_crop="Chickpea (Gram)",
            actual_sowing_date="2099-01-01",
            current_date=date(2026, 12, 2),
        )

    # Test clock allows simulating a future season
    monkeypatch.setenv("AGRISENSE_TEST_CURRENT_DATE", "2026-12-15")
    assert get_app_current_date() == date(2026, 12, 15)
    rec_fut = build_planting_record(
        plan,
        PUNE_PARCEL_A,
        actual_crop="Wheat",
        actual_sowing_date="2026-12-10",
    )
    assert rec_fut["actual_sowing_date"] == "2026-12-10"

    # Existing saved record created earlier with future date is preserved on disk and flagged later
    ws = generate_private_workspace_key()
    saved_fut, _ = save_planting_to_workspace(ws, rec_fut, field_name="Legacy Future Date Field")

    monkeypatch.delenv("AGRISENSE_TEST_CURRENT_DATE", raising=False)
    loaded = list_saved_plantings(ws)
    assert len(loaded) == 1
    assert loaded[0]["planting_id"] == saved_fut["planting_id"]

    check = validate_saved_planting_consistency(loaded[0], current_date=date(2026, 12, 2))
    assert check["is_consistent"] is False
    assert check["issue_code"] == "future_actual_sowing_date"
    assert "2026-12-10" in check["warning_message"]


def test_apptest_offline_assistant_monitoring_and_field_switch_clears_followup(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGRISENSE_TEMPLATE_REPORT_ONLY", "1")
    monkeypatch.setenv("AGRISENSE_TEST_CURRENT_DATE", "2026-12-02")

    # Seed one inconsistent saved record into a workspace and test My fields flagging
    plan_a = _make_plan(parcel=PUNE_PARCEL_A, sowing_date=date(2026, 10, 20), irrigation="Assured irrigation")
    rec_future = build_planting_record(
        plan_a,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date="2026-12-10",
        current_date=date(2026, 12, 15),
    )
    ws = generate_private_workspace_key()
    save_planting_to_workspace(ws, rec_future, field_name="Field A Future Sow")

    with _offline_patches(PUNE_PARCEL_A):
        at = AppTest.from_file("../app.py", default_timeout=45)
        at.run()
        assert not at.exception

        # Load Pune 20 Oct demo & set Assured irrigation
        next(b for b in at.button if b.label == "Demo: Try Pune 20 Oct Rabi example").click().run()
        assert not at.exception
        next(r for r in at.radio if r.label == "Irrigation availability").set_value("Assured irrigation").run()
        assert not at.exception

        # Click offline assistant button "Why is chickpea guidance insufficient?"
        next(b for b in at.button if b.label == "Why is chickpea guidance insufficient?").click().run()
        assert not at.exception
        all_md = "\n".join(m.value for m in at.markdown)
        assert "CRIDA-PUNE-1.12-CHICKPEA-IRRIGATED-BLANK" in all_md
        assert "Chickpea-Vikas" in all_md

        # Ask a follow-up question under Field A
        q_input = next(ti for ti in at.text_input if "ask your own question" in ti.label.lower())
        q_input.set_value("What changes if I lose irrigation?")
        next(b for b in at.button if b.label == "Ask").click().run()
        assert not at.exception
        all_md2 = "\n".join(m.value for m in at.markdown)
        assert "CRIDA-PUNE-1.12-SORGHUM-RAINFED" in all_md2

        # Verify future actual sowing date rejection on screen in Plan a crop
        next(s for s in at.selectbox if s.label == "Actual crop planted").set_value("Chickpea (Gram)").run()
        next(d for d in at.date_input if d.label == "Actual sowing date").set_value(date(2026, 12, 20)).run()
        next(b for b in at.button if b.label == "Confirm planting record").click().run()
        assert any("cannot be in the future" in e.value.lower() for e in at.error)

    # Now replace Field A with Field B -> Field A's answer must NEVER appear under Field B
    with _offline_patches(PUNE_PARCEL_B):
        at.run()
        assert not at.exception
        assert at.session_state["last_plan"]["field_id"] != plan_a["field_id"]
        assert "assistant_last_response" not in at.session_state or at.session_state["assistant_last_response"] is None

        # Check Monitor a field offline assistant button in synthetic mode
        next(r for r in at.radio if r.label == "Workflow").set_value("Monitor a field").run()
        assert not at.exception
        next(s for s in at.selectbox if s.label == "Imagery Provider").set_value("Synthetic Raster (Mock Mode)").run()
        next(b for b in at.button if b.label.startswith("Run analysis")).click().run()
        assert not at.exception
        next(b for b in at.button if b.label == "Which image gave me this NDVI?").click().run()
        assert not at.exception
        mon_md = "\n".join(m.value for m in at.markdown)
        assert "synthetic demonstration raster" in mon_md.lower()

    # Open My fields with the workspace key, verify warning & fix the future sowing date
    with _offline_patches(None):
        at.session_state["active_workspace_key"] = ws
        at.session_state["workflow_mode"] = "My fields"
        at.run()
        assert not at.exception
        assert any("2026-12-10" in w.value for w in at.warning)
        assert len(list_saved_plantings(ws)) == 1

        next(d for d in at.date_input if d.label == "Corrected actual sowing date").set_value(date(2026, 10, 24)).run()
        next(b for b in at.button if b.label == "Save corrected sowing date").click().run()
        assert not at.exception
        fixed_list = list_saved_plantings(ws)
        assert len(fixed_list) == 1
        assert fixed_list[0]["actual_sowing_date"] == "2026-10-24"
        assert not any("2026-12-10" in w.value for w in at.warning)
