"""
Milestone 6 Regression Tests: Variety Scope & Geometry-Derived Field Replacement
--------------------------------------------------------------------------------
Verifies:
1. Pune, 20 Oct, assured irrigation, chickpea:
   - Unknown variety -> Insufficient guidance + conditional Vikas/Vishwas note + question
   - Chickpea-Vikas (documented variety) -> Fits the documented sowing window (MPKV)
   - Other / unlisted variety & Digvijay (outside rule scope) -> Insufficient guidance
2. Pune, 20 Oct, jowar preserves rainfed (Outside) vs assured irrigation (Fits) vs unknown (Depends).
3. Replacing Pune Field A with Pune Field B (different polygons in Pune) yields
   distinct geometry-derived field_id, area, and distinct Markdown/PDF/JSON outputs.
4. Changing only decision_date and source_mode updates both plan and Markdown/PDF outputs.
"""
from datetime import date
from unittest.mock import patch

from utils.crop_planner import (
    build_planning_report_markdown,
    evaluate_pune_rabi_plan,
)
from utils.geo import point_radius_to_geojson
from utils.pdfexport import build_pdf


PUNE_FIELD_A = point_radius_to_geojson(18.15, 74.58, radius_km=1.5)  # Baramati (~7.07 km2)
PUNE_FIELD_B = point_radius_to_geojson(18.75, 73.85, radius_km=2.5)  # Khed/Chakan (~19.6 km2)


def _by_crop(plan):
    return {c["crop_key"]: c for c in plan["candidates"]}


def test_pune_oct_20_irrigated_chickpea_three_variety_cases():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        p_unk = evaluate_pune_rabi_plan(
            PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Unknown"},
        )
        p_vikas = evaluate_pune_rabi_plan(
            PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Chickpea-Vikas"},
        )
        p_other = evaluate_pune_rabi_plan(
            PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Other / unlisted variety"},
        )
        p_dig = evaluate_pune_rabi_plan(
            PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Digvijay"},
        )

    c_unk = _by_crop(p_unk)["chickpea"]
    c_vikas = _by_crop(p_vikas)["chickpea"]
    c_other = _by_crop(p_other)["chickpea"]
    c_dig = _by_crop(p_dig)["chickpea"]

    assert c_unk["status"] == "Insufficient guidance"
    assert "Chickpea-Vikas" in c_unk["deciding_condition"]
    assert p_unk["next_question"] is not None

    assert c_vikas["status"] == "Fits the documented sowing window"
    assert "Chickpea-Vikas" in c_vikas["deciding_condition"]

    assert c_other["status"] == "Insufficient guidance"
    assert "does not apply" in c_other["limitations"].lower()
    assert c_dig["status"] == "Insufficient guidance"
    assert "does not apply" in c_dig["limitations"].lower()


def test_pune_oct_20_jowar_preserves_rainfed_vs_irrigated():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        rf = evaluate_pune_rabi_plan(PUNE_FIELD_A, date(2026, 10, 20), "rabi", "rainfed")
        ir = evaluate_pune_rabi_plan(PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation")
        un = evaluate_pune_rabi_plan(PUNE_FIELD_A, date(2026, 10, 20), "rabi", "unknown")

    assert _by_crop(rf)["rabi_jowar"]["status"] == "Outside the documented window"
    assert _by_crop(ir)["rabi_jowar"]["status"] == "Fits the documented sowing window"
    assert _by_crop(un)["rabi_jowar"]["status"] == "Depends on irrigation or moisture"


def test_replace_pune_field_a_with_field_b_distinguishes_exports():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan_a = evaluate_pune_rabi_plan(
            PUNE_FIELD_A, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 18), field_label="Area 1",
        )
        plan_b = evaluate_pune_rabi_plan(
            PUNE_FIELD_B, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 18), field_label="Area 1",
        )

    assert plan_a["field_id"] != plan_b["field_id"]
    assert plan_a["area_hectares"] != plan_b["area_hectares"]

    md_a = build_planning_report_markdown(plan_a)
    md_b = build_planning_report_markdown(plan_b)
    assert plan_a["field_id"] in md_a and plan_b["field_id"] not in md_a
    assert plan_b["field_id"] in md_b and plan_a["field_id"] not in md_b

    pdf_a = build_pdf(md_a, {"district": f"Pune ({plan_a['field_id']})", "season": "Rabi", "crop_type": "Pre-Sowing Plan", "generated_at": "2026-10-18"})
    pdf_b = build_pdf(md_b, {"district": f"Pune ({plan_b['field_id']})", "season": "Rabi", "crop_type": "Pre-Sowing Plan", "generated_at": "2026-10-18"})
    assert pdf_a != pdf_b

    # Changing decision_date and baseline_calendar_only updates report directly
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan_b2 = evaluate_pune_rabi_plan(
            PUNE_FIELD_B, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 19), baseline_calendar_only=True,
            varieties={"chickpea": "Chickpea-Vikas"}, field_label="Area 1",
        )
    md_b2 = build_planning_report_markdown(plan_b2)
    assert "2026-10-19" in md_b2
    assert "Baseline" in md_b2
    assert _by_crop(plan_b2)["chickpea"]["status"] == "Insufficient guidance"
