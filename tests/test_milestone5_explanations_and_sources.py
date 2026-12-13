"""
Milestone 5 Regression Tests: Audited Sources, "Sources differ", & "Why this result?"
------------------------------------------------------------------------------------
Verifies:
1. Every rule in PUNE_RABI_RULES has a direct document URL (not homepage),
   geographic_scope, section_or_page, and no placeholder publication_date.
2. October jowar pair and blank chickpea cell (CRIDA baseline vs MPKV attribution).
3. Wheat on 20 Oct (assured irrigation): CRIDA 15 Oct-15 Nov vs MPKV 1 Nov-15 Nov
   -> 'Sources differ' with both windows; on 5 Nov -> 'Fits the documented sowing window'.
4. Inapplicable dated bulletin (future-issued or expired) excluded by decision_date.
5. Replacing a Pune field with an out-of-pilot field refreshes plan and Markdown export.
"""
from datetime import date
from unittest.mock import patch

from utils.crop_planner import (
    PUNE_RABI_RULES,
    build_planning_report_markdown,
    evaluate_pune_rabi_plan,
)
from utils.geo import point_radius_to_geojson


PUNE_FIELD = point_radius_to_geojson(18.15, 74.58, radius_km=2.0)
AKOLA_FIELD = point_radius_to_geojson(20.70, 77.00, radius_km=2.0)


def _by_crop(plan):
    return {c["crop_key"]: c for c in plan["candidates"]}


def test_all_rules_have_direct_urls_and_no_placeholder_dates():
    for r in PUNE_RABI_RULES:
        assert r["url"].endswith(".pdf"), f"Rule {r['rule_id']} must link to direct PDF"
        assert r["geographic_scope"]
        assert r["section_or_page"]
        assert r["publication_date"] != "2024-01-01"
        assert r["publication_date"] != "2011-03-31"


def test_oct_20_jowar_and_chickpea_blank_vs_mpkv_attribution():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        # Baseline CRIDA 1.12 only: chickpea irrigated is blank -> Insufficient guidance
        p_base = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation", baseline_calendar_only=True
        )
        cp_base = _by_crop(p_base)["chickpea"]
        assert cp_base["status"] == "Insufficient guidance"
        assert "blank" in cp_base["why_this_result"]["limitation"].lower()
        assert "measure moisture" not in cp_base["missing_info"].lower()

        # With MPKV guidance enabled & variety='Unknown': district-level stays Insufficient guidance
        # and narrower Vikas/Vishwas guidance is shown conditionally
        p_full_unk = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation", baseline_calendar_only=False
        )
        cp_unk = _by_crop(p_full_unk)["chickpea"]
        assert cp_unk["status"] == "Insufficient guidance"
        assert "Chickpea-Vikas" in cp_unk["deciding_condition"]
        assert p_full_unk["next_question"] is not None

        # When documented variety Chickpea-Vikas is selected, MPKV fills irrigated chickpea gap
        p_full_vikas = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation",
            baseline_calendar_only=False, varieties={"chickpea": "Chickpea-Vikas"},
        )
        cp_vikas = _by_crop(p_full_vikas)["chickpea"]
        assert cp_vikas["status"] == "Fits the documented sowing window"
        assert "MPKV" in cp_vikas["why_this_result"]["limitation"]
        assert any("07%20-%20Cheackpea" in w["url"] for w in cp_vikas["why_this_result"]["applicable_windows"])

        # Jowar unknown on 20 Oct asks irrigation question
        p_unk = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "unknown", baseline_calendar_only=False
        )
        assert _by_crop(p_unk)["rabi_jowar"]["status"] == "Depends on irrigation or moisture"
        assert p_unk["next_question"] is not None


def test_wheat_sources_differ_on_oct_20_and_agree_on_nov_5():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        # Only when NI-5643 is selected do both CRIDA (15 Oct-15 Nov) and MPKV NI-5643 (1 Nov-15 Nov) apply
        p_oct = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation",
            baseline_calendar_only=False, varieties={"wheat": "NI-5643"},
        )
        w_oct = _by_crop(p_oct)["wheat"]
        assert w_oct["status"] == "Sources differ"
        assert "15 Oct - 15 Nov" in w_oct["deciding_condition"]
        assert "1 Nov - 15 Nov" in w_oct["deciding_condition"]

        p_nov = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 11, 5), "rabi", "assured_irrigation",
            baseline_calendar_only=False, varieties={"wheat": "NI-5643"},
        )
        w_nov = _by_crop(p_nov)["wheat"]
        assert w_nov["status"] == "Fits the documented sowing window"


def test_inapplicable_bulletin_and_field_replacement_refresh():
    bulletins = [
        {"id": "B_FUTURE", "publication_date": "2026-10-25", "valid_from": "2026-10-15", "valid_to": "2026-10-30"},
        {"id": "B_EXPIRED", "publication_date": "2026-09-01", "valid_from": "2026-09-15", "valid_to": "2026-10-10"},
    ]
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        p_pune = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 20), bulletins=bulletins,
        )
        assert p_pune["in_pilot"] is True
        assert p_pune["active_bulletins"] == []
        assert len(p_pune["excluded_bulletins"]) == 2
        md_pune = build_planning_report_markdown(p_pune, field_label="Pune Field")
        assert "Pre-Sowing Crop Plan — Pune District" in md_pune

    # Replace with outside-Pune field -> must not retain Pune recommendation
    with patch("utils.districts._reverse_geocode_district", return_value="Akola"):
        p_akola = evaluate_pune_rabi_plan(
            AKOLA_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 20), bulletins=bulletins,
        )
        assert p_akola["in_pilot"] is False
        md_akola = build_planning_report_markdown(p_akola, field_label="Akola Field")
        assert "Outside Pilot Coverage" in md_akola
        assert "Rabi Jowar" not in md_akola
