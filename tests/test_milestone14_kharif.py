from datetime import date
from unittest.mock import patch

from agents.planning_graph import run_planning_graph
from utils.geo import point_radius_to_geojson
from utils.maharashtra_kharif_rules import CROPS, kharif_coverage, kharif_rules


def test_statewide_table_provenance_and_scope():
    coverage = kharif_coverage()
    assert coverage["total_districts"] == 36 and 0 < coverage["covered_districts"] < 36
    rules = [r for row in coverage["rows"] for r in kharif_rules(row["District"])]
    assert {r["crop"] for r in rules} == set(CROPS)
    assert all(r["season"] == "kharif" and r["url"].startswith("https://") and "PDF page" in r["section_or_page"] for r in rules)


def test_pune_seasons_do_not_leak_and_unverified_district_takes_gap():
    parcel = point_radius_to_geojson(18.15, 74.58, .1)
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan = run_planning_graph(polygon_geojson=parcel, target_season="kharif", irrigation="rainfed",
                                  sowing_date=date(2026, 6, 15), use_llm=False)
    candidates = {c["crop_key"]: c for c in plan["candidates"]}
    assert candidates["bajra"]["status"].startswith("Fits")
    assert candidates["cotton"]["status"] == "Insufficient guidance"
    assert "rabi_jowar" not in candidates
    from utils.planting import build_planting_record
    planting = build_planting_record(plan, parcel, actual_crop=candidates["jowar"]["crop"],
                                     actual_sowing_date=date(2026, 6, 15), current_date=date(2026, 6, 16))
    assert planting["actual_crop_key"] == "jowar"
    with patch("utils.districts._reverse_geocode_district", return_value="Raigad"):
        gap = run_planning_graph(polygon_geojson=parcel, target_season="kharif", sowing_date=date(2026, 6, 15), use_llm=False)
    assert not gap["candidates"] and any(s["node"] == "record_gap_branch" for s in gap["execution_trace"])
