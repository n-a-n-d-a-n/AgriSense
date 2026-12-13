"""
Milestone 10 Tests: Statewide Maharashtra Rabi Planning (36 Districts),
LangGraph + LangChain Orchestration, Non-Pune End-to-End Handoff,
and Restored Labelled Satellite Monitoring Map.
"""
from datetime import date
import json

import numpy as np

from agents.graph import run_pipeline
from agents.planning_graph import run_planning_graph
from app import _build_result_map
from utils.crop_planner import (
    evaluate_maharashtra_rabi_plan,
    evaluate_pune_rabi_plan,
)
from utils.districts import DISTRICTS
from utils.field_store import (
    generate_private_workspace_key,
    list_workspace_assessments,
    save_assessment_to_workspace,
    save_planting_to_workspace,
    serialize_planting_export,
)
from utils.geo import canonical_field_id, point_radius_to_geojson
from utils.maharashtra_rabi_rules import (
    MPKV_JURISDICTION_DISTRICTS,
    get_maharashtra_district_coverage_table,
)
from utils.planning_explainer import explain_plan_with_langchain, validate_plan_explanation


def test_36_district_coverage_table_and_regional_scope():
    cov = get_maharashtra_district_coverage_table()
    assert cov["total_districts"] == 36
    assert cov["covered_districts"] == 33
    assert cov["gap_districts"] == 3
    table_dists = {r["District"] for r in cov["rows"]}
    assert table_dists == set(DISTRICTS.keys())

    gap_names = sorted(r["District"] for r in cov["rows"] if not r["Covered"])
    assert gap_names == ["Mumbai City", "Mumbai Suburban", "Yavatmal"]

    for row in cov["rows"]:
        if row["Covered"]:
            assert row["Document URL"].startswith("https://www.icar-crida.res.in/")
            assert "1.12" in row["Section / Page"]
            assert row["Documented Rabi Crops"] != "None in Sec 1.12"


def test_pune_regression_preserved_and_five_regions_covered():
    pune_poly = point_radius_to_geojson(18.15, 74.58, 2.0)
    p_old = evaluate_pune_rabi_plan(pune_poly, date(2026, 10, 20), irrigation="unknown")
    p_new = evaluate_maharashtra_rabi_plan(pune_poly, date(2026, 10, 20), irrigation="unknown")
    assert p_new["field_id"] == p_old["field_id"]
    assert p_new["candidates"] == p_old["candidates"]
    assert p_new["next_question"] == p_old["next_question"]

    # Representative parcels in all 5 regions
    regional_cases = [
        # Vidarbha (Akola: irrigated 20 Oct -> chickpea fits, wheat outside; rainfed -> insufficient guidance)
        ("Akola", 20.70, 77.00, date(2026, 10, 20), "assured_irrigation", "Chickpea (Gram)", "Fits the documented sowing window"),
        # Marathwada (Hingoli: 20 Oct irrigated chickpea fits)
        ("Hingoli", 19.72, 77.12, date(2026, 10, 20), "assured_irrigation", "Chickpea (Gram)", "Fits the documented sowing window"),
        # Western Maharashtra (Solapur: 20 Oct irrigated chickpea fits)
        ("Solapur", 17.66, 75.91, date(2026, 10, 20), "assured_irrigation", "Chickpea (Gram)", "Fits the documented sowing window"),
        # Konkan (Ratnagiri: groundnut wrap-around 8 Dec - 14 Jan -> 5 Jan fits!)
        ("Ratnagiri", 16.99, 73.31, date(2027, 1, 5), "assured_irrigation", "Groundnut (Rabi/Summer)", "Fits the documented sowing window"),
        # North Maharashtra (Nashik: 5 Nov irrigated wheat fits)
        ("Nashik", 20.00, 73.79, date(2026, 11, 5), "assured_irrigation", "Wheat", "Fits the documented sowing window"),
    ]
    for exp_dist, lat, lon, sow_d, irrig, target_crop, exp_status in regional_cases:
        poly = point_radius_to_geojson(lat, lon, 1.5)
        res = evaluate_maharashtra_rabi_plan(poly, sow_d, irrigation=irrig)
        assert res["in_pilot"] is True
        assert res["district"] == exp_dist
        cand = next(c for c in res["candidates"] if c["crop"] == target_crop)
        assert cand["status"] == exp_status
        # Outside MPKV 10-district jurisdiction, MPKV variety rules must not leak
        if exp_dist not in MPKV_JURISDICTION_DISTRICTS:
            assert res["source_mode"] == "baseline_crida_only"
            assert all("MPKV Rahuri" not in s["publisher"] for s in cand["sources"])


def test_contrasting_input_sensitivity_and_insufficient_evidence_gap():
    # Contrasting example 1: Akola on 20 Oct — changing irrigation Rainfed -> Assured irrigation changes Chickpea
    akola_poly = point_radius_to_geojson(20.70, 77.00, 1.5)
    ak_unk = run_planning_graph(polygon_geojson=akola_poly, sowing_date=date(2026, 10, 20), irrigation="unknown", use_llm=False)
    assert any(stp["node"] == "ask_followup" for stp in ak_unk["execution_trace"])
    ak_rf = run_planning_graph(polygon_geojson=akola_poly, sowing_date=date(2026, 10, 20), irrigation="rainfed", use_llm=False)
    ak_ir = run_planning_graph(polygon_geojson=akola_poly, sowing_date=date(2026, 10, 20), irrigation="assured_irrigation", use_llm=False)
    ck_rf = next(c for c in ak_rf["candidates"] if c["crop_key"] == "chickpea")
    ck_ir = next(c for c in ak_ir["candidates"] if c["crop_key"] == "chickpea")
    assert ck_rf["status"] == "Insufficient guidance"
    assert ck_ir["status"] == "Fits the documented sowing window"

    # Contrasting example 2: Yavatmal (Vidarbha) has blank Rabi Section 1.12 -> explicit evidence gap branch
    yav_poly = point_radius_to_geojson(20.39, 78.12, 1.5)
    yav_plan = run_planning_graph(polygon_geojson=yav_poly, sowing_date=date(2026, 10, 20), irrigation="assured_irrigation", use_llm=False)
    assert yav_plan["in_pilot"] is False
    assert yav_plan["district"] == "Yavatmal"
    assert yav_plan["district_covered"] is False
    assert any(stp["node"] == "record_gap_branch" for stp in yav_plan["execution_trace"])


def test_langchain_explainer_validation_and_template_fallback(monkeypatch):
    monkeypatch.setenv("AGRISENSE_TEMPLATE_REPORT_ONLY", "1")
    hingoli_poly = point_radius_to_geojson(19.72, 77.12, 1.5)
    plan = run_planning_graph(polygon_geojson=hingoli_poly, sowing_date=date(2026, 10, 20), irrigation="assured_irrigation")
    expl = plan["explanation"]
    assert expl["explanation_mode"] == "langchain-template-fallback"
    assert expl["langchain_pipeline"] == "ChatPromptTemplate | RunnableLambda"
    assert expl["validation_passed"] is True
    assert any("CRIDA-HINGOLI-1.12" in c for c in expl["citations_used"])

    # Fabricated citation in model fixture must fail validator and trigger template fallback
    bad_fixture = {
        "response": {
            "headline": "Hingoli Chickpea Fits",
            "applicable_windows_summary": ["Chickpea (Gram): Fits the documented sowing window"],
            "deciding_factors": ["2026-10-20"],
            "what_would_change_answer": "Irrigation",
            "citations_used": ["FAKE-RULE-999"],
        }
    }
    res_bad = explain_plan_with_langchain(plan, model_fixture=bad_fixture, use_llm=True)
    assert res_bad["explanation_mode"] == "langchain-template-fallback"
    assert "FAKE-RULE-999" in (res_bad["fallback_reason"] or "")

    # Valid structured model fixture passes directly
    good_fixture = {
        "response": {
            "headline": "Hingoli (Marathwada) on 2026-10-20: Chickpea (Gram) fits.",
            "applicable_windows_summary": ["Chickpea (Gram): Fits the documented sowing window"],
            "deciding_factors": ["Evaluated 2026-10-20 under assured irrigation."],
            "what_would_change_answer": "Rainfed regime narrows Chickpea window.",
            "citations_used": expl["citations_used"],
        }
    }
    res_good = explain_plan_with_langchain(plan, model_fixture=good_fixture, use_llm=True)
    assert res_good["explanation_mode"] == "langchain-model-fixture"
    assert res_good["validation_passed"] is True
    ok, errs = validate_plan_explanation(res_good, plan, expl["citations_used"])
    assert ok and not errs


def test_non_pune_field_id_survival_and_labelled_monitoring_map(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGRISENSE_TEMPLATE_REPORT_ONLY", "1")
    from utils.planting import build_handoff_payload, build_planting_record, validate_monitoring_handoff

    hingoli_poly = point_radius_to_geojson(19.72, 77.12, 1.5)
    expected_fid = canonical_field_id(hingoli_poly)
    plan = run_planning_graph(polygon_geojson=hingoli_poly, sowing_date=date(2026, 10, 20), irrigation="assured_irrigation")
    assert plan["field_id"] == expected_fid

    rec = build_planting_record(
        plan,
        hingoli_poly,
        actual_crop="Chickpea (Gram)",
        actual_sowing_date="2026-10-22",
        current_date=date(2026, 12, 2),
    )
    ws = generate_private_workspace_key()
    saved_rec, _ = save_planting_to_workspace(ws, rec, field_name="Hingoli Demo Parcel")
    handoff = build_handoff_payload(plan, hingoli_poly, saved_rec)
    ok_h, _, val_h = validate_monitoring_handoff(handoff)
    assert ok_h and val_h["field_id"] == expected_fid

    mon_res = run_pipeline(
        hingoli_poly,
        date(2026, 11, 15),
        date(2026, 11, 29),
        force_mock=True,
        field_id=expected_fid,
        planting_record=saved_rec,
    )
    assert mon_res["field_id"] == expected_fid
    assert mon_res["temporal_context"]["actual_sowing_date"] == "2026-10-22"

    save_assessment_to_workspace(ws, mon_res, field_name="Hingoli Demo Parcel")
    saved_a = list_workspace_assessments(ws, field_id=expected_fid)
    assert len(saved_a) == 1 and saved_a[0]["actual_sowing_date"] == "2026-10-22"
    exported = json.loads(serialize_planting_export(saved_rec))
    assert exported["planting_record"]["field_id"] == expected_fid and "workspace_key" not in exported["planting_record"]

    # Verify restored _build_result_map HTML labels + overlay toggling preserve outline
    ndvi_arr = np.full((16, 16), 0.42, dtype=float)
    conf_arr = np.full((16, 16), 0.75, dtype=float)
    m_ndvi = _build_result_map(
        hingoli_poly,
        ndvi_arr,
        conf_arr,
        "chickpea",
        basemap="Satellite (Esri)",
        overlay_mode="NDVI (Vigor)",
        field_label="Hingoli Demo Parcel",
        field_id=expected_fid,
        area_ha=plan["area_ha"],
        district="Hingoli",
        farmer_reported_crop="Chickpea (Gram)",
        imagery_source="Synthetic Raster Generator (Mock Mode)",
        primary_acq_date="2026-11-29",
        latest_real_date=None,
        is_synthetic=True,
        mean_ndvi=0.42,
    )
    html_ndvi = m_ndvi.get_root().render()
    assert "World_Imagery" in html_ndvi
    assert "World_Boundaries_and_Places" in html_ndvi
    assert "agrisense-tile-warn" in html_ndvi
    assert "Hingoli Demo Parcel" in html_ndvi
    assert expected_fid in html_ndvi
    assert "Chickpea (Gram)" in html_ndvi
    assert "Index: NDVI (Vigor)" in html_ndvi
    assert "2026-11-29" in html_ndvi
    assert "SYNTHETIC MOCK RASTER" in html_ndvi

    from pathlib import Path
    app_src = Path(__file__).resolve().parent.parent / "app.py"
    assert "Labelled satellite map" in app_src.read_text(encoding="utf-8")

    m_none = _build_result_map(
        hingoli_poly,
        ndvi_arr,
        conf_arr,
        "chickpea",
        basemap="Satellite (Esri)",
        overlay_mode="None (Basemap only)",
        field_label="Hingoli Demo Parcel",
        field_id=expected_fid,
        area_ha=plan["area_ha"],
        district="Hingoli",
        farmer_reported_crop="Chickpea (Gram)",
        imagery_source="AWS Earth Search Sentinel-2 L2A",
        primary_acq_date="2026-10-25",
        latest_real_date="2026-11-04",
        is_synthetic=False,
        mean_ndvi=0.42,
    )
    html_none = m_none.get_root().render()
    assert expected_fid in html_none
    assert "Hingoli Demo Parcel" in html_none
    assert "Overlay: Hidden (Basemap only)" in html_none
    assert "Newer seasonal pass logged: 2026-11-04" in html_none


def test_manual_drawn_polygon_retention_replacement_multi_and_clear():
    """Regression: transient None/empty st_folium responses on rerun, collapse, or basemap switch must never wipe drawn parcels."""
    from utils.geo import canonical_field_id, reconcile_drawn_polygons

    p1 = {
        "type": "Polygon",
        "coordinates": [[[77.00, 20.70], [77.01, 20.70], [77.01, 20.71], [77.00, 20.71], [77.00, 20.70]]],
    }
    p2 = {
        "type": "Polygon",
        "coordinates": [[[74.57, 18.14], [74.58, 18.14], [74.58, 18.15], [74.57, 18.15], [74.57, 18.14]]],
    }
    p1_edited = {
        "type": "Polygon",
        "coordinates": [[[77.00, 20.70], [77.015, 20.70], [77.015, 20.71], [77.00, 20.71], [77.00, 20.70]]],
    }
    fid1 = canonical_field_id(p1)
    fid2 = canonical_field_id(p2)
    assert fid1 != fid2

    # 1. Draw p1 on Satellite map instance (open)
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": [{"type": "Feature", "geometry": p1}]},
        aoi_mode="Manual map drawing",
        map_instance_id="area_map_0_sat_Manual map drawing_manual|open",
        prev_saved=[],
        prev_instance_id=None,
        prev_instance_had_live=False,
    )
    assert [canonical_field_id(p) for p in saved] == [fid1]
    assert had_live is True

    # 2. Transient empty/None return on same instance (e.g., widget rerun before Run) preserves p1
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": None},
        aoi_mode="Manual map drawing",
        map_instance_id=inst,
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=had_live,
    )
    assert [canonical_field_id(p) for p in saved] == [fid1]

    # 3. Expander collapse after Run analysis remounts component with empty initial all_drawings -> retains p1
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": []},
        aoi_mode="Manual map drawing",
        map_instance_id="area_map_0_sat_Manual map drawing_manual|collapsed",
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=had_live,
    )
    assert [canonical_field_id(p) for p in saved] == [fid1]
    assert had_live is False

    # 4. Basemap switch Satellite -> Streets -> initial empty all_drawings -> retains p1
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": []},
        aoi_mode="Manual map drawing",
        map_instance_id="area_map_0_osm_Manual map drawing_manual|open",
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=had_live,
    )
    assert [canonical_field_id(p) for p in saved] == [fid1]

    # 5. Draw replacement polygon p2 on Streets -> replaces p1 cleanly
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": [{"type": "Feature", "geometry": p2}]},
        aoi_mode="Manual map drawing",
        map_instance_id=inst,
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=had_live,
    )
    assert [canonical_field_id(p) for p in saved] == [fid2]
    assert had_live is True

    # 6. Multi-area + deliberate edit + explicit Leaflet.Draw trash delete-all on same live instance
    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": [{"geometry": p1_edited}, {"geometry": p2}]},
        aoi_mode="Manual map drawing",
        map_instance_id=inst,
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=had_live,
    )
    assert len(saved) == 2

    saved, inst, had_live = reconcile_drawn_polygons(
        {"all_drawings": []},
        aoi_mode="Manual map drawing",
        map_instance_id=inst,
        prev_saved=saved,
        prev_instance_id=inst,
        prev_instance_had_live=True,
    )
    assert saved == []
    assert had_live is False
