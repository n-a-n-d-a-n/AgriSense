"""Run the same example field through the pre-sowing graph with three water regimes."""
from datetime import date
from unittest.mock import patch

from agents.planning_graph import run_planning_graph
from utils.districts import AOI_PRESETS
from utils.geo import point_radius_to_geojson


def main() -> None:
    preset = AOI_PRESETS["Pune (Baramati)"]
    field = point_radius_to_geojson(preset["lat"], preset["lon"], radius_km=0.1)
    sowing = date(2026, 10, 20)
    print(f"Baramati | Rabi jowar | {sowing} | District calendar only")
    print("Illustrative field. Verify local conditions before making a planting decision.")

    # Skip only the network lookup. The planner must still resolve the preset
    # from its geometry, evaluate the real rules and validate the explanation.
    with patch("utils.districts._reverse_geocode_district", return_value=None):
        for irrigation in ("unknown", "rainfed", "assured_irrigation"):
            plan = run_planning_graph(
                polygon_geojson=field,
                sowing_date=sowing,
                decision_date=date(2026, 10, 1),
                target_season="rabi",
                irrigation=irrigation,
                baseline_calendar_only=True,
                use_llm=False,
            )
            crop = next((c for c in plan["candidates"] if c["crop_key"] == "rabi_jowar"), None)
            if not crop or not plan["explanation"]["validation_passed"]:
                raise RuntimeError(f"No validated Rabi jowar result for {irrigation}.")

            print(f"\n{irrigation.replace('_', ' ').capitalize()} | {crop['status']}")
            if plan["next_question"]:
                print(plan["next_question"])
            for source in crop["sources"]:
                print(f"  {source['window_label']}  [{source['rule_id']}]")
            print("  " + " -> ".join(step["node"] for step in plan["execution_trace"]))


if __name__ == "__main__":
    main()
