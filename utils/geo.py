"""
Geometry and AOI helpers for validating, parsing, and measuring user-drawn
or provided areas of interest before submission to satellite APIs or crop planning.
"""
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Tuple
from shapely.geometry import shape, box, Point, Polygon, MultiPolygon, mapping
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity
from shapely import wkt

import utils.config as config
from utils.config import MAHARASHTRA_BBOX, MAX_AREA_KM2

# Fallback degrees-to-km conversion at Maharashtra's latitude (~19°N).
_KM_PER_DEG_LAT = 111.0
_KM_PER_DEG_LON = 105.0  # cos(19°) * 111
MIN_FIELD_AREA_HA = 0.01  # 100 m^2 = 0.0001 km^2


def _round_coords_for_id(coords: Any) -> Any:
    if isinstance(coords, (list, tuple)):
        if coords and isinstance(coords[0], (int, float)):
            return [round(float(coords[0]), 6), round(float(coords[1]), 6)]
        return [_round_coords_for_id(c) for c in coords]
    return coords


def canonical_field_id(geojson: Any) -> str:
    """Derive a deterministic FLD-XXXXXXXX identifier from normalized geometry."""
    if not geojson:
        return "FLD-NONE"
    try:
        geom = polygon_from_geojson(geojson)
        if geom.is_empty:
            return "FLD-NONE"
        geo_norm = mapping(geom)
        if "coordinates" in geo_norm:
            geo_norm["coordinates"] = _round_coords_for_id(geo_norm["coordinates"])
        canon = json.dumps(geo_norm, sort_keys=True)
        digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()[:8].upper()
        return f"FLD-{digest}"
    except Exception:
        return "FLD-INVALID"


def format_area_ha(area_ha: Optional[float]) -> str:
    """Format an area in hectares with parcel-appropriate precision."""
    if area_ha is None or not math.isfinite(float(area_ha)):
        return "N/A"
    val = float(area_ha)
    if abs(val) < 10.0:
        return f"{val:.2f} ha"
    return f"{val:,.1f} ha"


def _all_coords_finite(geom: BaseGeometry) -> bool:
    """Verify every coordinate in a Polygon or MultiPolygon is finite."""
    parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    for part in parts:
        if not isinstance(part, Polygon):
            return False
        for ring in [part.exterior, *part.interiors]:
            for coord in ring.coords:
                if len(coord) < 2 or not (math.isfinite(coord[0]) and math.isfinite(coord[1])):
                    return False
    return True


def _looks_swapped_maharashtra_latlon(minx: float, miny: float, maxx: float, maxy: float) -> bool:
    """Detect probable swapped (lat, lon) order matching Maharashtra's extents."""
    lon_min, lat_min, lon_max, lat_max = MAHARASHTRA_BBOX
    return (
        lat_min <= minx <= lat_max
        and lat_min <= maxx <= lat_max
        and lon_min <= miny <= lon_max
        and lon_min <= maxy <= lon_max
    )


def _geodesic_area_m2(geom: BaseGeometry) -> Tuple[float, str]:
    """Compute true surface area in m^2 on the WGS84 ellipsoid per polygon part."""
    if geom.is_empty:
        return 0.0, "empty"
    parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    try:
        import pyproj
        geod = pyproj.Geod(ellps="WGS84")
        total_m2 = 0.0
        for part in parts:
            area_part, _ = geod.geometry_area_perimeter(part)
            total_m2 += abs(float(area_part))
        return total_m2, "wgs84_geodesic"
    except Exception:
        minx, miny, maxx, maxy = geom.bounds
        mean_lat = (miny + maxy) / 2.0
        km_per_deg_lon = math.cos(math.radians(mean_lat)) * 111.32
        deg_area = geom.area
        area_m2 = abs(float(deg_area * _KM_PER_DEG_LAT * km_per_deg_lon)) * 1_000_000.0
        return area_m2, "spherical_fallback"


def _geodesic_bbox_dims_m(minx: float, miny: float, maxx: float, maxy: float) -> Tuple[float, float]:
    """Compute bounding-box east-west width and north-south height in metres."""
    mid_lat = (miny + maxy) / 2.0
    mid_lon = (minx + maxx) / 2.0
    try:
        import pyproj
        geod = pyproj.Geod(ellps="WGS84")
        _, _, width_m = geod.inv(minx, mid_lat, maxx, mid_lat)
        _, _, height_m = geod.inv(mid_lon, miny, mid_lon, maxy)
        return abs(float(width_m)), abs(float(height_m))
    except Exception:
        m_per_deg_lat = _KM_PER_DEG_LAT * 1000.0
        m_per_deg_lon = math.cos(math.radians(mid_lat)) * 111_320.0
        return abs(maxx - minx) * m_per_deg_lon, abs(maxy - miny) * m_per_deg_lat


def measure_polygon_metrics(geom: BaseGeometry) -> Dict[str, Any]:
    """Single authoritative calculation of metric area, bbox size, and centroid from geometry."""
    area_m2_exact, area_method = _geodesic_area_m2(geom)
    minx, miny, maxx, maxy = geom.bounds
    width_m, height_m = _geodesic_bbox_dims_m(minx, miny, maxx, maxy)
    bbox_area_m2 = width_m * height_m
    fill_ratio = (area_m2_exact / bbox_area_m2) if bbox_area_m2 > 0 else 0.0
    centroid = geom.centroid

    area_ha_exact = area_m2_exact / 10_000.0
    area_km2_exact = area_m2_exact / 1_000_000.0
    area_ha_val = round(area_ha_exact, 4)

    return {
        "area_m2": round(area_m2_exact, 2),
        "area_ha": area_ha_val,
        "area_hectares": area_ha_val,
        "area_km2": round(area_km2_exact, 6),
        "bbox_width_m": round(width_m, 2),
        "bbox_height_m": round(height_m, 2),
        "bbox_area_m2": round(bbox_area_m2, 2),
        "bbox_fill_ratio": round(fill_ratio, 4),
        "bounds": (round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)),
        "centroid_lat": round(float(centroid.y), 6),
        "centroid_lon": round(float(centroid.x), 6),
        "area_method": area_method,
    }


def approx_area_km2(geom: BaseGeometry) -> float:
    """Calculates authoritative WGS84 ellipsoidal geodesic area in square kilometers."""
    if geom.is_empty:
        return 0.0
    area_m2, _ = _geodesic_area_m2(geom)
    return area_m2 / 1_000_000.0


def polygon_from_geojson(geojson: Any) -> BaseGeometry:
    """Convert a GeoJSON geometry/feature dict or WKT string into a shapely geometry.
    Handles GeoJSON Feature, FeatureCollection, Polygon, MultiPolygon, and WKT strings.
    """
    if isinstance(geojson, str):
        text = geojson.strip()
        if text.startswith("{"):
            import json
            geojson = json.loads(text)
        else:
            return wkt.loads(text)

    if isinstance(geojson, dict):
        if geojson.get("type") == "Feature":
            geojson = geojson.get("geometry", {})
        elif geojson.get("type") == "FeatureCollection":
            features = geojson.get("features", [])
            if not features:
                raise ValueError("FeatureCollection contains no features.")
            geojson = features[0].get("geometry", {})

        return shape(geojson)

    raise ValueError(f"Unsupported geometry type: {type(geojson)}")


def point_radius_to_geojson(lat: float, lon: float, radius_km: float = 1.0, as_circle: bool = True) -> dict:
    """
    Generates an AOI geometry from a center point and radius in kilometers.
    
    If as_circle=True (default):
      Constructs a true metric circular polygon using an Azimuthal Equidistant (AEQD)
      projection centered at (lat, lon) with metric radius (radius_km * 1000.0 m)
      and 32 quad segments (128 vertices), then projects back to WGS84 (EPSG:4326).
      This avoids degree-buffering distortion and accurately models a circular field parcel.
    If as_circle=False:
      Constructs the axis-aligned bounding box enclosing the circular buffer.
    """
    from shapely.geometry import mapping
    if as_circle:
        try:
            import pyproj
            from shapely.geometry import Point
            from shapely.ops import transform
            aeqd = pyproj.CRS(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m")
            wgs84 = pyproj.CRS("EPSG:4326")
            project_to_wgs84 = pyproj.Transformer.from_crs(aeqd, wgs84, always_xy=True).transform
            circle_m = Point(0, 0).buffer(radius_km * 1000.0, quad_segs=32)
            circle_geo = transform(project_to_wgs84, circle_m)
            return mapping(circle_geo)
        except Exception:
            pass  # Fall back to box if projection fails

    delta_lat = radius_km / _KM_PER_DEG_LAT
    delta_lon = radius_km / _KM_PER_DEG_LON
    poly = box(lon - delta_lon, lat - delta_lat, lon + delta_lon, lat + delta_lat)
    return mapping(poly)


def validate_field_geometry(
    geojson: Any,
    *,
    min_area_ha: float = MIN_FIELD_AREA_HA,
    max_area_ha: Optional[float] = None,
    warn_max_area_ha: Optional[float] = None,
    restrict_to_maharashtra: Optional[bool] = None,
) -> Dict[str, Any]:
    """Validate GeoJSON/WKT geometry and compute authoritative metric area & bbox stats."""
    eff_restrict = config.RESTRICT_TO_MAHARASHTRA if restrict_to_maharashtra is None else restrict_to_maharashtra
    base_fail: Dict[str, Any] = {
        "geometry_valid": False,
        "validation_passed": False,
        "validation_errors": [],
        "geometry_warnings": [],
        "crs_status": "invalid",
        "area_m2": None,
        "area_ha": None,
        "area_hectares": None,
        "area_km2": None,
        "bbox_width_m": None,
        "bbox_height_m": None,
        "bbox_area_m2": None,
        "bbox_fill_ratio": None,
        "bounds": None,
        "centroid_lat": None,
        "centroid_lon": None,
        "area_method": None,
        "geom": None,
    }

    try:
        geom = polygon_from_geojson(geojson)
    except Exception as e:
        base_fail["validation_errors"] = [f"Could not parse geometry: {e}"]
        return base_fail

    if geom.is_empty:
        base_fail["validation_errors"] = ["The drawn shape is empty. Please draw a closed boundary."]
        return base_fail

    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        base_fail["validation_errors"] = [
            f"Unsupported geometry type '{geom.geom_type}'; expected Polygon or MultiPolygon."
        ]
        return base_fail

    if not _all_coords_finite(geom):
        base_fail["validation_errors"] = ["Polygon contains non-finite (NaN or Inf) coordinates."]
        return base_fail

    minx, miny, maxx, maxy = geom.bounds
    if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0 and -90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
        base_fail["crs_status"] = "invalid_or_projected_crs"
        base_fail["validation_errors"] = [
            f"Coordinates ({minx:.2f}, {miny:.2f}) to ({maxx:.2f}, {maxy:.2f}) are outside WGS-84 "
            "lon [-180, 180], lat [-90, 90] bounds (possible projected metric CRS such as UTM). "
            "Coordinates were not reinterpreted."
        ]
        return base_fail

    if (maxx - minx) > 180.0:
        base_fail["crs_status"] = "invalid_antimeridian_span"
        base_fail["validation_errors"] = [
            f"Longitude span ({minx:.2f} to {maxx:.2f}) exceeds 180 degrees; invalid field boundary."
        ]
        return base_fail

    if _looks_swapped_maharashtra_latlon(minx, miny, maxx, maxy):
        base_fail["crs_status"] = "swapped_lat_lon_suspected"
        base_fail["validation_errors"] = [
            f"Coordinates ({minx:.4f}, {miny:.4f}) to ({maxx:.4f}, {maxy:.4f}) appear to use swapped "
            "(lat, lon) order instead of GeoJSON (lon, lat) for Maharashtra. "
            "Coordinates were not silently swapped."
        ]
        return base_fail

    if not geom.is_valid:
        reason = explain_validity(geom)
        base_fail["validation_errors"] = [
            f"Invalid or self-intersecting polygon geometry ({reason}). Please redraw without crossing edges."
        ]
        return base_fail

    metrics = measure_polygon_metrics(geom)
    errors: List[str] = []
    warnings: List[str] = []

    if eff_restrict:
        maha_box = box(*MAHARASHTRA_BBOX)
        if not geom.intersects(maha_box):
            errors.append(
                "Selected area is outside Maharashtra (lon 72.6°-80.9°E, lat 15.6°-22.1°N). "
                "Current product setting restricts queries to Maharashtra. "
                "Set RESTRICT_TO_MAHARASHTRA=false to analyze any global AOI."
            )

    area_m2 = metrics["area_m2"]
    area_ha = metrics["area_ha"]
    area_km2 = metrics["area_km2"]
    width_m = metrics["bbox_width_m"]
    height_m = metrics["bbox_height_m"]
    bbox_area_m2 = metrics["bbox_area_m2"]
    fill_ratio = metrics["bbox_fill_ratio"]

    if area_ha < min_area_ha:
        errors.append(
            f"Selected area ({format_area_ha(area_ha)} / {area_m2:.1f} m²) is too small "
            f"(< {min_area_ha:.2f} hectares / {min_area_ha * 10_000:.0f} m²). Please select a field parcel."
        )

    if max_area_ha is not None and area_ha > max_area_ha:
        errors.append(
            f"Selected area ({format_area_ha(area_ha)} / {area_km2:,.2f} km²) exceeds the "
            f"{max_area_ha:,.0f} ha ({max_area_ha / 100.0:,.1f} km²) limit for a single query. "
            "Zoom in and draw a smaller field boundary."
        )

    max_dim_m = max(width_m, height_m)
    min_dim_m = min(width_m, height_m)
    effective_width_m = (area_m2 / max_dim_m) if max_dim_m > 0 else 0.0

    if min_dim_m < 1.0 or effective_width_m < 1.0:
        errors.append(
            f"Polygon dimensions ({width_m:.2f} m × {height_m:.2f} m, effective width {effective_width_m:.2f} m) "
            "are unrealistically narrow (< 1 m)."
        )
    elif bbox_area_m2 <= 0 or area_m2 > bbox_area_m2 * 1.02 or fill_ratio < 0.002:
        errors.append(
            f"Polygon area ({area_m2:,.1f} m²) is inconsistent with bounding-box dimensions "
            f"({width_m:,.1f} m × {height_m:,.1f} m, fill ratio {fill_ratio:.4f})."
        )
    elif fill_ratio < 0.05:
        warnings.append(
            f"Highly elongated or irregular boundary: measured area ({format_area_ha(area_ha)}) is "
            f"{fill_ratio * 100:.1f}% of its {width_m:,.0f} m × {height_m:,.0f} m bounding box."
        )

    if not errors and warn_max_area_ha is not None and area_ha > warn_max_area_ha:
        warnings.append(
            f"Selected boundary spans {format_area_ha(area_ha)} ({area_km2:.2f} km²), which is village/cluster "
            "scale (> 500 ha) rather than a single farm field."
        )

    return {
        "geometry_valid": True,
        "validation_passed": len(errors) == 0,
        "validation_errors": errors,
        "geometry_warnings": warnings,
        "crs_status": "wgs84_ok",
        **metrics,
        "geom": geom,
    }


def validate_polygon(geojson: Any) -> Tuple[bool, str]:
    """
    Returns (is_valid, message). Rigorously checks:
      1. Geometry parsing (GeoJSON or WKT) and non-empty Polygon/MultiPolygon
      2. Valid WGS84 lon [-180, 180], lat [-90, 90] and swapped-coordinate detection
      3. Strict topological validity (rejects self-intersections)
      4. State bounding constraint (if RESTRICT_TO_MAHARASHTRA is enabled)
      5. Minimum parcel area and MAX_AREA_KM2 limit
    """
    res = validate_field_geometry(
        geojson,
        min_area_ha=MIN_FIELD_AREA_HA,
        max_area_ha=MAX_AREA_KM2 * 100.0,
    )
    if not res["validation_passed"]:
        return False, " ".join(res["validation_errors"])
    return True, f"Valid AOI selection (~{res['area_km2']:,.2f} km² / {format_area_ha(res['area_ha'])})."


def get_aoi_metadata(geojson: Any) -> dict:
    """Extracts authoritative bounding box, centroid, field ID, and metric area statistics."""
    geom = polygon_from_geojson(geojson)
    if geom.is_empty or geom.geom_type not in ("Polygon", "MultiPolygon") or not geom.is_valid:
        reason = explain_validity(geom) if not geom.is_empty else "empty geometry"
        raise ValueError(f"Invalid AOI geometry ({reason}).")
    metrics = measure_polygon_metrics(geom)
    return {
        "field_id": canonical_field_id(geojson),
        **metrics,
        "geometry_valid": True,
    }


def reconcile_drawn_polygons(
    map_data: Any,
    *,
    aoi_mode: str,
    map_instance_id: str,
    prev_saved: Optional[List[dict]] = None,
    prev_instance_id: Optional[str] = None,
    prev_instance_had_live: bool = False,
) -> Tuple[List[dict], str, bool]:
    """Reconcile client map drawings with session state across reruns and remounts.

    Preserves previously drawn polygons across unrelated widget reruns, basemap
    switches, and container remounts (where st_folium transiently returns None or
    an initial empty list), while honoring non-empty draws/edits and deliberate
    Leaflet.Draw deletions on the same mounted map instance.
    """
    saved_list = [dict(p) for p in (prev_saved or []) if isinstance(p, dict)]
    if aoi_mode != "Manual map drawing":
        return saved_list, str(prev_instance_id or map_instance_id), False

    has_all_key = isinstance(map_data, dict) and ("all_drawings" in map_data)
    raw_list = map_data.get("all_drawings") if has_all_key else None
    live_polys = (
        [f["geometry"] for f in raw_list if isinstance(f, dict) and isinstance(f.get("geometry"), dict)]
        if isinstance(raw_list, list)
        else []
    )
    if live_polys:
        return live_polys, map_instance_id, True

    same_instance = prev_instance_id is not None and map_instance_id == prev_instance_id
    explicit_empty_on_live_map = isinstance(raw_list, list) and len(raw_list) == 0
    if same_instance and prev_instance_had_live and explicit_empty_on_live_map:
        return [], map_instance_id, False

    next_had_live = prev_instance_had_live if same_instance else False
    return saved_list, map_instance_id, next_had_live
