"""
Milestone 4 Regression Tests: Pre-Sowing Crop Planner (Pune District Rabi Pilot)
------------------------------------------------------------------------------
Verifies:
1. Paired 20 October inputs for Pune Rabi Jowar (baseline_calendar_only=True):
   irrigated -> Fits, rainfed -> Outside, unknown -> Depends on irrigation + question.
2. First day, last day, and one day outside documented CRIDA 1.12 windows.
3. Date where irrigation does not change status (e.g. 5 Nov) -> no unnecessary question.
4. Blank cell ('Insufficient guidance'), out-of-pilot district, and dated bulletin filtering.
5. October sowing with target_season='rabi', offline execution, and PDF export.
"""
from datetime import date
from unittest.mock import patch

from utils.crop_planner import (
    build_planning_report_markdown,
    evaluate_pune_rabi_plan,
    verify_pune_pilot_district,
)
from utils.geo import point_radius_to_geojson
from utils.pdfexport import build_pdf


PUNE_FIELD = point_radius_to_geojson(18.15, 74.58, radius_km=2.0)  # Baramati, Pune
AKOLA_FIELD = point_radius_to_geojson(20.70, 77.00, radius_km=2.0)


def _by_crop(plan):
    return {c["crop_key"]: c for c in plan["candidates"]}


def test_paired_oct_20_pune_rabi_jowar_baseline_calendar_only():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        p_irr = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), target_season="rabi",
            irrigation="assured_irrigation", baseline_calendar_only=True,
        )
        p_rain = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), target_season="rabi",
            irrigation="rainfed", baseline_calendar_only=True,
        )
        p_unk = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), target_season="rabi",
            irrigation="unknown", baseline_calendar_only=True,
        )

    assert _by_crop(p_irr)["rabi_jowar"]["status"] == "Fits the documented sowing window"
    assert _by_crop(p_rain)["rabi_jowar"]["status"] == "Outside the documented window"
    j_unk = _by_crop(p_unk)["rabi_jowar"]
    assert j_unk["status"] == "Depends on irrigation or moisture"
    assert p_unk["next_question"] is not None
    assert "Rabi Jowar" in p_unk["next_question"]


def test_boundary_days_first_last_and_outside():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        # Rabi Jowar rainfed: 15 Sep - 15 Oct
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 9, 15), "rabi", "rainfed"))["rabi_jowar"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 15), "rabi", "rainfed"))["rabi_jowar"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 16), "rabi", "rainfed"))["rabi_jowar"]["status"] == "Outside the documented window"

        # Rabi Jowar irrigated: 15 Oct - 30 Oct
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 15), "rabi", "assured_irrigation"))["rabi_jowar"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 30), "rabi", "assured_irrigation"))["rabi_jowar"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 31), "rabi", "assured_irrigation"))["rabi_jowar"]["status"] == "Outside the documented window"

        # Chickpea rainfed (CRIDA 1.12 baseline): 20 Oct - 10 Nov
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 20), "rabi", "rainfed", baseline_calendar_only=True))["chickpea"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 11, 10), "rabi", "rainfed", baseline_calendar_only=True))["chickpea"]["status"] == "Fits the documented sowing window"
        assert _by_crop(evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 11, 11), "rabi", "rainfed", baseline_calendar_only=True))["chickpea"]["status"] == "Outside the documented window"


def test_irrigation_insensitive_date_avoids_unnecessary_question():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan = evaluate_pune_rabi_plan(
            PUNE_FIELD,
            date(2026, 11, 20),
            target_season="rabi",
            irrigation="unknown",
            varieties={"chickpea": "Chickpea-Vikas"},
        )
    crops = _by_crop(plan)
    assert crops["rabi_jowar"]["status"] == "Outside the documented window"
    assert crops["chickpea"]["status"] == "Outside the documented window"
    assert crops["wheat"]["status"] == "Outside the documented window"
    assert plan["next_question"] is None


def test_blank_cell_out_of_pilot_and_dated_bulletins():
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        # CRIDA 1.12 baseline only has a blank cell for irrigated chickpea
        p_blank = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation", baseline_calendar_only=True
        )
        assert _by_crop(p_blank)["chickpea"]["status"] == "Insufficient guidance"
        assert "blank" in _by_crop(p_blank)["chickpea"]["limitations"].lower()

        # Dated bulletin filtering: future-dated or out-of-window excluded
        bulletins = [
            {
                "id": "BUL-FUTURE",
                "publication_date": "2026-10-25",
                "valid_from": "2026-10-15",
                "valid_to": "2026-10-30",
            },
            {
                "id": "BUL-EXPIRED",
                "publication_date": "2026-09-01",
                "valid_from": "2026-09-15",
                "valid_to": "2026-10-10",
            },
            {
                "id": "BUL-VALID",
                "publication_date": "2026-10-15",
                "valid_from": "2026-10-15",
                "valid_to": "2026-10-30",
            },
        ]
        p_bul = evaluate_pune_rabi_plan(
            PUNE_FIELD, date(2026, 10, 20), "rabi", "assured_irrigation",
            decision_date=date(2026, 10, 20), bulletins=bulletins,
        )
        assert [b["id"] for b in p_bul["active_bulletins"]] == ["BUL-VALID"]
        assert {b["id"] for b in p_bul["excluded_bulletins"]} == {"BUL-FUTURE", "BUL-EXPIRED"}

    # Out-of-pilot field & nearest-match rejection
    with patch("utils.districts._reverse_geocode_district", return_value="Akola"):
        p_akola = evaluate_pune_rabi_plan(AKOLA_FIELD, date(2026, 10, 20), "rabi", "unknown")
        assert p_akola["in_pilot"] is False
        assert "Pune" in p_akola["pilot_message"]

    with patch("utils.districts.locate_district", return_value="Pune (nearest match)"):
        ok, dist, msg = verify_pune_pilot_district(PUNE_FIELD)
        assert ok is False
        assert "uncertain" in msg.lower()


def test_offline_planning_and_pdf_export_without_network():
    # Simulate all external network services unavailable
    with patch("requests.get", side_effect=RuntimeError("Offline")), \
         patch("requests.post", side_effect=RuntimeError("Offline")):
        plan = evaluate_pune_rabi_plan(PUNE_FIELD, date(2026, 10, 20), target_season="rabi", irrigation="unknown")
        assert plan["in_pilot"] is True
        assert plan["offline_only"] is True
        md = build_planning_report_markdown(plan, field_label="Pune (Baramati)")
        assert "Pre-Sowing Crop Plan" in md
        pdf_bytes = build_pdf(
            md,
            {
                "district": "Pune",
                "season": "Rabi (Pre-Sowing Plan)",
                "crop_type": "Pre-Sowing Plan (Jowar / Chickpea / Wheat)",
                "generated_at": "2026-10-20 09:00",
            },
        )
        assert pdf_bytes.startswith(b"%PDF")
