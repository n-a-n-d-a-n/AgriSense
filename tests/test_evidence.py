from datetime import date, timedelta
import json
from unittest.mock import patch

import pytest

from agents.planning_graph import run_planning_graph
from scripts.evaluate_fields import evaluate
from utils.geo import point_radius_to_geojson
from utils.maharashtra_kharif_rules import kharif_coverage, kharif_rules
from utils.ml_crop_classifier import SIGNATURES


@pytest.mark.parametrize("district,water,crops,first,last", [
    ("Sangli", "rainfed", "jowar soybean", "06-15", "06-30"),
    ("Sangli", "rainfed", "bajra", "06-15", "07-15"),
    ("Sangli", "assured_irrigation", "soybean", "05-15", "05-30"),
    ("Sangli", "assured_irrigation", "jowar", "06-15", "06-30"),
    ("Amravati", "rainfed", "cotton", "06-15", "06-30"),
    ("Amravati", "rainfed", "soybean", "06-15", "07-15"),
    ("Amravati", "rainfed", "tur jowar", "06-15", "07-10"),
])
def test_sourced_kharif_boundaries(district, water, crops, first, last):
    assert kharif_coverage()["covered_districts"] == 23
    lat, lon = (17.1, 74.6) if district == "Sangli" else (20.93, 77.75)
    parcel = point_radius_to_geojson(lat, lon, .1)
    start, end = (date.fromisoformat("2026-" + d) for d in (first, last))
    day = timedelta(days=1)
    with patch("utils.districts._reverse_geocode_district", return_value=district):
        for when, fits in [(start-day, False), (start, True), (end, True), (end+day, False)]:
            plan = run_planning_graph(polygon_geojson=parcel, target_season="kharif",
                                      irrigation=water, sowing_date=when, use_llm=False)
            candidates = {c["crop_key"]: c for c in plan["candidates"]}
            for crop in crops.split():
                result = candidates[crop]
                assert result["status"].startswith("Fits" if fits else "Outside")
                assert any(s["rule_id"] in {r["rule_id"] for r in kharif_rules(district)}
                           for s in result["sources"])


def sample(parcel, crop):
    return {"parcel_id": parcel, "crop": crop, "label_source": "synthetic test fixture",
            **{f"date_{i}": f"2026-0{i}-10" for i in range(1, 5)},
            **{f"ndvi_{i}": n for i, n in enumerate(SIGNATURES[crop], 1)}}


def test_holdout_is_disjoint_and_reports_aggregates():
    train = [sample("private-A", "cotton"), sample("private-B", "soybean")]
    test = [sample("private-C", "cotton"), sample("private-D", "soybean")]
    report = evaluate(train, test)
    assert report["holdout_parcels"] == 2 and "private-" not in json.dumps(report)
    assert report["heuristic"]["accuracy"] == 1
    for invalid in ({"parcel_id": " PRIVATE-a "}, {"date_2": "2026-01-10"}, {"ndvi_4": 2},
                    {"crop": "unknown"}, {"label_source": ""}):
        with pytest.raises(ValueError):
            evaluate(train, [test[0] | invalid])
