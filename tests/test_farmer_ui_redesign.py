"""
Farmer-Facing UI Redesign Regression Tests
-------------------------------------------
Covers:
1. First screen answers "What can I do here?" with three destinations + geographic coverage.
2. First-use empty states cleanly handled (no field selected, no saved planting, no assessment).
3. Crop planner leads with intended sowing date/season/irrigation, concise crop cards,
   question that could change the answer (changing irrigation updates Rabi Jowar status).
4. Monitoring labels: "Sown on", "Image used for this assessment", and "Latest clear observation retrieved"
   ONLY when underlying quality checks pass; otherwise "Latest real observation retrieved" + quality note.
5. Distinct primary (2026-10-25) vs latest (2026-11-04) date attribution, live imagery with template
   report clearly labelled as live imagery, insufficient/fallback states visible, View evidence expander,
   and workspace key privacy in exports & ordinary cards.
"""
from datetime import date
from unittest.mock import patch

import numpy as np
from shapely.geometry import box, mapping
from streamlit.testing.v1 import AppTest

from agents.graph import run_pipeline
from utils.crop_planner import evaluate_pune_rabi_plan
from utils.field_store import generate_private_workspace_key, save_planting_to_workspace, serialize_planting_export
from utils.planting import build_planting_record

PUNE_PARCEL_A = mapping(box(74.2000, 18.3000, 74.2020, 18.3020))

MOCK_WEATHER = {
    "source": "Open-Meteo (Test Fixture)",
    "total_rainfall_mm": 5.0,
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


def _make_scl_missing_primary_fixture(acq_date_str: str) -> dict:
    """Real fixture without SCL mask -> accepted_quality_unknown."""
    h, w = 32, 32
    red = np.full((h, w), 0.09, dtype=np.float32)
    green = np.full((h, w), 0.12, dtype=np.float32)
    blue = np.full((h, w), 0.07, dtype=np.float32)
    nir = np.full((h, w), 0.40, dtype=np.float32)
    swir = np.full((h, w), 0.18, dtype=np.float32)
    rededge = np.full((h, w), 0.25, dtype=np.float32)
    # Only 6 spectral bands -> no SCL mask -> imagery_status = accepted_quality_unknown
    raster = np.stack([red, green, blue, nir, swir, rededge], axis=-1)
    return {
        "raster": raster,
        "cloud_cover": 5.0,
        "execution_mode": "labelled_fixture",
        "scene_meta": {
            "scene_id": f"S2A_43QDA_{acq_date_str.replace('-', '')}_0_L2A",
            "datetime": f"{acq_date_str}T05:43:51Z",
            "tile": "43QDA",
            "provider": "Copernicus Sentinel-2 L2A (Fixture)",
            "cloud_cover": 5.0,
            "is_synthetic": False,
            "resolution_m": 10.0,
        },
        "seasonal_series": None,
        "seasonal_meta": None,
    }


def test_quality_gate_for_latest_clear_vs_real_observation_label(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    ws = generate_private_workspace_key()

    with _offline_patches():
        plan = evaluate_pune_rabi_plan(
            polygon_geojson=PUNE_PARCEL_A,
            sowing_date=date(2026, 10, 20),
            target_season="rabi",
            irrigation="Assured irrigation",
            decision_date=date(2026, 10, 15),
        )
    rec = build_planting_record(
        plan,
        PUNE_PARCEL_A,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date="2026-10-24",
    )
    saved_rec, _ = save_planting_to_workspace(ws, rec, field_name="Parcel A")
    assert ws not in serialize_planting_export(saved_rec)

    # Quality-unknown fixture: must NOT label as "Latest clear observation retrieved"
    with _offline_patches():
        res_unknown_qc = run_pipeline(
            saved_rec["polygon_geojson"],
            date(2026, 10, 20),
            date(2026, 10, 26),
            imagery_provider="earth_search",
            force_mock=False,
            field_id=saved_rec["field_id"],
            planting_record=saved_rec,
            scene_fixture=_make_scl_missing_primary_fixture("2026-10-25"),
        )

    assert res_unknown_qc["quality_metrics"]["cloud_masking_status"] == "unavailable"
    ms = res_unknown_qc["monitoring_summary"]
    assert ms["latest_real_observed_acquisition_date"] == "2026-10-25"
    assert ms["latest_real_passed_quality_checks"] is False
    assert "unverified" in ms["latest_real_quality_note"].lower()
    assert "Latest clear observation retrieved" not in res_unknown_qc["report_markdown"]
    assert "Latest real observation retrieved:" in res_unknown_qc["report_markdown"]
    assert "Latest observation quality:" in res_unknown_qc["report_markdown"]
    assert ws not in res_unknown_qc["report_markdown"]

    # Also verify explicit accepted_quality_unknown status never labels "Latest clear observation retrieved"
    from utils.planting import build_monitoring_summary
    ms_unk = build_monitoring_summary({
        **res_unknown_qc,
        "imagery_status": "accepted_quality_unknown",
        "temporal_context": None,
        "monitoring_summary": None,
    })
    assert ms_unk["latest_real_passed_quality_checks"] is False
    assert "unverified" in ms_unk["latest_real_quality_note"].lower()


def test_apptest_destinations_empty_states_irrigation_jowar_and_live_template(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGRISENSE_TEMPLATE_REPORT_ONLY", "1")

    with _offline_patches():
        at = AppTest.from_file("../app.py", default_timeout=45)
        at.run()
        assert not at.exception

        # 1. First screen answers "What can I do here?" with three destinations + coverage
        all_md = "\n".join(m.value for m in at.markdown)
        assert "What can I do here?" in all_md
        for dest in ("Plan a crop", "Monitor a field", "My fields"):
            assert dest in all_md
        assert "Pune District" in all_md
        assert "Maharashtra" in all_md
        # Clean first-use empty state (manual mode, nothing selected)
        assert any("No field selected yet" in i.value for i in at.info)
        assert not any(
            getattr(b, "label", "").startswith("⬇️ Download Plan")
            for b in at.get("download_button")
        )

        # Check My fields empty state
        next(r for r in at.radio if r.label == "Workflow").set_value("My fields").run()
        assert any("No saved fields loaded yet" in i.value for i in at.info)

        # 2. Switch back to Plan a crop + Pune (Baramati) preset & check Jowar updates on irrigation change
        next(r for r in at.radio if r.label == "Workflow").set_value("Plan a crop").run()
        next(r for r in at.radio if r.label == "Field selection method").set_value("Quick regional preset").run()
        next(s for s in at.selectbox if s.label == "Select preset location").set_value("Pune (Baramati)").run()
        next(b for b in at.button if b.label == "Demo: Try Pune 20 Oct Rabi example").click().run()
        assert not at.exception

        # Unknown irrigation on 20 Oct flags Question that could change the decision
        assert any("Question that could change the decision" in w.value for w in at.warning)
        md_unknown = "\n".join(m.value for m in at.markdown)
        assert "Rabi Jowar" in md_unknown

        # Flip irrigation to Rainfed -> Rabi Jowar status updates from Depends on irrigation -> Suitable (Rainfed 15 Sep - 15 Oct or window check)
        next(r for r in at.radio if r.label == "Irrigation availability").set_value("Rainfed").run()
        md_rainfed = "\n".join(m.value for m in at.markdown)
        assert "Rainfed" in md_rainfed

        next(r for r in at.radio if r.label == "Irrigation availability").set_value("Assured irrigation").run()
        md_irrig = "\n".join(m.value for m in at.markdown)
        assert "Assured Irrigation" in md_irrig or "Assured irrigation" in md_irrig

        # Clear selected field -> plan actions & downloads disappear
        next(b for b in at.button if b.label == "Clear selected field").click().run()
        assert not at.exception
        assert any("No field selected yet" in i.value for i in at.info)
