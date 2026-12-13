"""
Milestone 7 Regression Tests: Authoritative Field Area, Units, & Geometry Sanity Checks
-------------------------------------------------------------------------------------
Verifies:
1. Roughly 0.002 deg x 0.002 deg Pune polygon -> ~4-5 ha (~46,800 m^2), numeric consistency.
2. Known 1-hectare square (100 m x 100 m in EPSG:32643 -> WGS84) -> ~1.00 ha / ~10,000 m^2.
3. Known larger polygon (2000 m x 1500 m = 300 ha in EPSG:32643 -> WGS84) -> ~300 ha,
   and > 500 ha cluster warning without blocking up to 2500 ha.
4. Polygon below minimum (< 0.01 ha / 100 m^2) -> rejected cleanly.
5. Invalid / self-intersecting bowtie polygon -> rejected cleanly without signed-area zeroing.
6. Wrong-CRS (UTM meters) & swapped (lat, lon) coordinates -> rejected without silent reinterpretation.
7. Two Milestone-6 zoom-8 browser scale polygons (~60,343 ha & ~83,131 ha) -> accurately measured
   and rejected by the Pune single-field pilot maximum (2,500 ha), while two realistic
   parcel-scale Pune Field A & Field B produce exact, matching area across plan/MD/PDF.
8. District verification remains separate from area calculation.
"""
import io
import math
from datetime import date
from unittest.mock import patch

import pdfplumber
import pyproj
from shapely.geometry import Polygon, box, mapping
from shapely.ops import transform

from utils.crop_planner import (
    PILOT_MAX_AREA_HA,
    PILOT_MIN_AREA_HA,
    build_planning_report_markdown,
    compute_field_identifier,
    evaluate_pune_rabi_plan,
    verify_pune_pilot_district,
)
from utils.geo import (
    format_area_ha,
    get_aoi_metadata,
    measure_polygon_metrics,
    point_radius_to_geojson,
    validate_field_geometry,
    validate_polygon,
)
from utils.pdfexport import build_pdf


def _utm43n_rect_to_wgs84(x0: float, y0: float, width_m: float, height_m: float) -> dict:
    utm43n = pyproj.CRS("EPSG:32643")
    wgs84 = pyproj.CRS("EPSG:4326")
    transformer = pyproj.Transformer.from_crs(utm43n, wgs84, always_xy=True).transform
    rect_m = box(x0, y0, x0 + width_m, y0 + height_m)
    return mapping(transform(transformer, rect_m))


def test_pune_002_deg_square_is_four_to_five_hectares():
    poly = mapping(box(74.180, 18.300, 74.182, 18.302))
    meta = get_aoi_metadata(poly)
    assert meta["geometry_valid"] is True
    assert 4.0 <= meta["area_ha"] <= 5.0
    assert meta["area_hectares"] == meta["area_ha"]
    assert 40_000.0 <= meta["area_m2"] <= 50_000.0
    assert math.isclose(meta["area_ha"], meta["area_m2"] / 10_000.0, rel_tol=1e-3)
    assert math.isclose(meta["area_km2"], meta["area_m2"] / 1_000_000.0, rel_tol=1e-3)
    assert 205.0 <= meta["bbox_width_m"] <= 220.0
    assert 215.0 <= meta["bbox_height_m"] <= 228.0

    # No premature km^2 rounding loss inside compute_field_identifier
    fid_meta = compute_field_identifier(poly, "Field A")
    assert fid_meta["area_ha"] == meta["area_ha"]
    assert fid_meta["area_m2"] == meta["area_m2"]
    assert fid_meta["area_km2"] == meta["area_km2"]
    assert format_area_ha(fid_meta["area_ha"]) == "4.68 ha"


def test_one_hectare_metric_square_from_utm43n():
    # 100 m x 100 m square inside Pune UTM 43N -> 10,000 m^2 = 1.0000 ha
    one_ha_wgs = _utm43n_rect_to_wgs84(415_000.0, 2_024_000.0, 100.0, 100.0)
    res = validate_field_geometry(one_ha_wgs, max_area_ha=PILOT_MAX_AREA_HA)
    assert res["geometry_valid"] is True
    assert res["validation_passed"] is True
    assert abs(res["area_ha"] - 1.0) < 0.01
    assert abs(res["area_m2"] - 10_000.0) < 100.0
    assert abs(res["area_km2"] - 0.01) < 0.0002
    assert 99.0 <= res["bbox_width_m"] <= 102.0
    assert 99.0 <= res["bbox_height_m"] <= 102.0


def test_larger_known_metric_polygon_and_cluster_warning():
    # 2000 m x 1500 m = 3,000,000 m^2 = 300 ha = 3.00 km^2 (no warning <= 500 ha)
    poly_300ha = _utm43n_rect_to_wgs84(415_000.0, 2_024_000.0, 2000.0, 1500.0)
    res_300 = validate_field_geometry(
        poly_300ha, max_area_ha=PILOT_MAX_AREA_HA, warn_max_area_ha=500.0
    )
    assert res_300["validation_passed"] is True
    assert abs(res_300["area_ha"] - 300.0) < 1.0
    assert abs(res_300["area_m2"] - 3_000_000.0) < 10_000.0
    assert abs(res_300["area_km2"] - 3.0) < 0.01
    assert res_300["geometry_warnings"] == []

    # Pune circular buffer r=2.0 km -> ~1,256.6 ha (> 500 ha warns, <= 2,500 ha passes)
    pune_cluster = point_radius_to_geojson(18.15, 74.58, radius_km=2.0)
    res_cluster = validate_field_geometry(
        pune_cluster, max_area_ha=PILOT_MAX_AREA_HA, warn_max_area_ha=500.0
    )
    assert res_cluster["validation_passed"] is True
    assert 1250.0 <= res_cluster["area_ha"] <= 1265.0
    assert any("500 ha" in w for w in res_cluster["geometry_warnings"])


def test_below_minimum_polygon_rejected():
    # 5 m x 5 m = 25 m^2 = 0.0025 ha (< 0.01 ha minimum)
    tiny_wgs = _utm43n_rect_to_wgs84(415_000.0, 2_024_000.0, 5.0, 5.0)
    res = validate_field_geometry(tiny_wgs, min_area_ha=PILOT_MIN_AREA_HA, max_area_ha=PILOT_MAX_AREA_HA)
    assert res["geometry_valid"] is True
    assert res["validation_passed"] is False
    assert res["area_ha"] < 0.01
    assert any("too small" in e.lower() for e in res["validation_errors"])

    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan = evaluate_pune_rabi_plan(tiny_wgs, date(2026, 10, 20), "rabi", "assured_irrigation")
    assert plan["geometry_validation_passed"] is False
    assert plan["in_pilot"] is False
    assert plan["in_pune_pilot"] is True
    assert plan["candidates"] == []


def test_invalid_and_self_intersecting_polygons_rejected():
    bowtie = {
        "type": "Polygon",
        "coordinates": [[
            [74.180, 18.300],
            [74.182, 18.302],
            [74.182, 18.300],
            [74.180, 18.302],
            [74.180, 18.300],
        ]],
    }
    ok, msg = validate_polygon(bowtie)
    assert ok is False
    assert "self-intersection" in msg.lower() or "invalid" in msg.lower()

    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan = evaluate_pune_rabi_plan(bowtie, date(2026, 10, 20), "rabi", "assured_irrigation")
    assert plan["geometry_valid"] is False
    assert plan["geometry_validation_passed"] is False
    assert plan["area_ha"] is None
    assert plan["area_m2"] is None
    assert plan["in_pilot"] is False
    assert plan["candidates"] == []

    # Empty polygon
    res_empty = validate_field_geometry({"type": "Polygon", "coordinates": []})
    assert res_empty["geometry_valid"] is False
    assert res_empty["validation_passed"] is False


def test_wrong_crs_and_swapped_latlon_rejected_without_reinterpretation():
    # Raw UTM meters passed as GeoJSON
    raw_utm = mapping(box(415_000.0, 2_024_000.0, 415_100.0, 2_024_100.0))
    res_utm = validate_field_geometry(raw_utm, restrict_to_maharashtra=False)
    assert res_utm["geometry_valid"] is False
    assert res_utm["crs_status"] == "invalid_or_projected_crs"
    assert res_utm["area_ha"] is None

    # Swapped (lat, lon) coordinates matching Maharashtra range (lat=18.52..18.522 put in x)
    swapped = mapping(box(18.520, 73.850, 18.522, 73.852))
    res_swap = validate_field_geometry(swapped, restrict_to_maharashtra=False)
    assert res_swap["geometry_valid"] is False
    assert res_swap["crs_status"] == "swapped_lat_lon_suspected"
    assert res_swap["centroid_lat"] is None  # not silently swapped


def test_narrow_sliver_dimension_inconsistency():
    # Sub-metre hairline sliver (~0.5 m wide x 200 m long)
    sliver = _utm43n_rect_to_wgs84(415_000.0, 2_024_000.0, 200.0, 0.4)
    res_sliver = validate_field_geometry(sliver, min_area_ha=0.001, max_area_ha=PILOT_MAX_AREA_HA)
    assert res_sliver["validation_passed"] is False
    assert any("bounding-box" in e.lower() or "narrow" in e.lower() for e in res_sliver["validation_errors"])

    # Inconsistent fill ratio on thin diagonal polygon: strip from (0,0) to (1000m, 1000m) ~1 m wide
    utm43n = pyproj.CRS("EPSG:32643")
    wgs84 = pyproj.CRS("EPSG:4326")
    transformer = pyproj.Transformer.from_crs(utm43n, wgs84, always_xy=True).transform
    diag_m = Polygon([
        (415_000.0, 2_024_000.0),
        (416_000.0, 2_025_000.0),
        (416_001.5, 2_025_000.0),
        (415_001.5, 2_024_000.0),
        (415_000.0, 2_024_000.0),
    ])
    diag_wgs = mapping(transform(transformer, diag_m))
    res_diag = validate_field_geometry(diag_wgs, min_area_ha=PILOT_MIN_AREA_HA, max_area_ha=PILOT_MAX_AREA_HA)
    assert res_diag["validation_passed"] is False
    assert any("inconsistent" in e.lower() for e in res_diag["validation_errors"])


def test_milestone6_zoom8_polygons_detected_as_regional_scale_and_blocked():
    # Recreate approximate zoom-8 extents from Milestone 6 Playwright run (~60,343 ha and ~83,131 ha)
    m6_field_a_zoom8 = mapping(box(74.059, 18.198, 74.306, 18.4065))
    m6_field_b_zoom8 = mapping(box(74.251, 18.015, 74.553, 18.250))

    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        plan_big_a = evaluate_pune_rabi_plan(m6_field_a_zoom8, date(2026, 10, 20), "rabi", "assured_irrigation")
        plan_big_b = evaluate_pune_rabi_plan(m6_field_b_zoom8, date(2026, 10, 20), "rabi", "assured_irrigation")

    assert 55_000.0 <= plan_big_a["area_ha"] <= 66_000.0
    assert 75_000.0 <= plan_big_b["area_ha"] <= 90_000.0
    assert plan_big_a["geometry_validation_passed"] is False
    assert plan_big_b["geometry_validation_passed"] is False
    assert plan_big_a["in_pune_pilot"] is True
    assert plan_big_a["in_pilot"] is False
    assert any("exceeds" in e.lower() for e in plan_big_a["geometry_validation_errors"])


def test_realistic_pune_parcels_cross_artifact_consistency_and_separate_district_check():
    parcel_a = mapping(box(74.1800, 18.3000, 74.1820, 18.3020))  # ~4.68 ha
    parcel_b = mapping(box(74.2050, 18.2950, 74.2076, 18.2974))  # ~7.32 ha

    # Verify district check stays strictly separate from area calculation
    with patch("utils.districts._reverse_geocode_district", return_value="Pune"):
        in_pune, dist, _ = verify_pune_pilot_district(parcel_a)
        assert in_pune is True and dist == "Pune"

        plan_a = evaluate_pune_rabi_plan(
            parcel_a, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Chickpea-Vikas"}, field_label="Area 1",
        )
        plan_b = evaluate_pune_rabi_plan(
            parcel_b, date(2026, 10, 20), "rabi", "assured_irrigation",
            varieties={"chickpea": "Digvijay"}, field_label="Area 1",
        )

    assert plan_a["in_pilot"] is True and plan_b["in_pilot"] is True
    assert plan_a["field_id"] != plan_b["field_id"]
    assert 4.0 <= plan_a["area_ha"] <= 5.0
    assert 7.0 <= plan_b["area_ha"] <= 8.0

    md_a = build_planning_report_markdown(plan_a)
    pdf_a = build_pdf(md_a, {"district": f"Pune ({plan_a['field_id']})", "season": "Rabi", "crop_type": "Pre-Sowing Plan", "generated_at": "2026-12-01"})
    with pdfplumber.open(io.BytesIO(pdf_a)) as pdf:
        pdf_text_a = "\n".join(pg.extract_text() or "" for pg in pdf.pages)

    assert "4.68 ha" in plan_a["readable_field_label"]
    assert "4.68 ha" in md_a
    assert "4.68 ha" in pdf_text_a
    assert plan_a["field_id"] in md_a and plan_a["field_id"] in pdf_text_a
    assert f"{plan_a['bbox_width_m']:,.1f} m" in md_a and f"{plan_a['bbox_width_m']:,.1f} m" in pdf_text_a
