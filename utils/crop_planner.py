"""
Pre-Sowing Crop Planning Engine (Pilot: Pune District, Maharashtra)
--------------------------------------------------------------------
Evaluates documented recurring sowing-window rules (ICAR-CRIDA Agriculture
Contingency Plan for District: Pune, Section 1.12, and MPKV Rahuri variety
compendia) and optional dated advisories/bulletins for:
  - Rabi Jowar (Sorghum)
  - Chickpea (Gram)
  - Wheat

Variety-specific sources are applied ONLY at their documented variety scope.
When no variety is selected ('Unknown'), district-level results remain visible
and narrower variety guidance is presented conditionally.

Operates 100% offline using local verified rules without satellite imagery,
Open-Meteo weather, Gemini LLM, or API keys.
"""
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from shapely.geometry import box, shape

import utils.config as config_mod
import utils.districts as districts_mod
from utils.maharashtra_rabi_rules import (
    DISTRICT_METADATA,
    MAHARASHTRA_CROP_LABELS,
    MPKV_JURISDICTION_DISTRICTS,
    get_district_crops,
    get_maharashtra_district_coverage_table,
    get_rules_for_district,
)
from utils.geo import (
    MIN_FIELD_AREA_HA,
    canonical_field_id,
    format_area_ha,
    polygon_from_geojson,
    validate_field_geometry,
)


PILOT_DISTRICT = "Pune"
PILOT_SEASON = "rabi"
PILOT_CROPS = ("rabi_jowar", "chickpea", "wheat")
PILOT_MIN_AREA_HA = MIN_FIELD_AREA_HA
PILOT_WARN_MAX_AREA_HA = 500.0
PILOT_MAX_AREA_HA = 2500.0

CROP_LABELS = {
    "rabi_jowar": "Rabi Jowar (Sorghum)",
    "chickpea": "Chickpea (Gram)",
    "wheat": "Wheat",
}

VARIETY_OPTIONS: Dict[str, List[str]] = {
    "rabi_jowar": ["Unknown", "M-35-1", "Swati (RSV 9R/SPV 504)", "Other / unlisted variety"],
    "chickpea": ["Unknown", "Chickpea-Vikas", "Chickpea-Vishwas", "Vijay", "Digvijay", "Other / unlisted variety"],
    "wheat": ["Unknown", "NI-5643", "N-5439", "Triambak", "Tapovan", "Other / unlisted variety"],
}

CRIDA_PUNE_URL = (
    "https://www.icar-crida.res.in/CP/Maharastra/MPKVV,%20Rahuri/MH8-%20PUNE%2031.03.2011.pdf"
)
MPKV_SORGHUM_URL = "https://mpkv.ac.in/Uploads/Research/03%20-%20Rabi%20Jwar_20230824040659.pdf"
MPKV_WHEAT_URL = "https://mpkv.ac.in/Uploads/Research/04%20-%20Wheat_20250822024052.pdf"
MPKV_CHICKPEA_URL = "https://mpkv.ac.in/Uploads/Research/07%20-%20Cheackpea_20200108055942.pdf"

PUNE_RABI_RULES: List[Dict[str, Any]] = [
    {
        "rule_id": "CRIDA-PUNE-1.12-SORGHUM-RAINFED",
        "crop": "rabi_jowar",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (9, 15),   # 15 September
        "window_end": (10, 15),    # 15 October
        "window_label": "15 Sep - 15 Oct",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": False,
        "variety_notes": "CRIDA Section 1.12 calendar gives district-level rainfed dates (no variety specified).",
        "condition_note": "Rainfed rabi sorghum sowing window in Pune.",
    },
    {
        "rule_id": "MPKV-SORGHUM-SWATI-RAINFED",
        "crop": "rabi_jowar",
        "district": "Pune",
        "geographic_scope": "MPKV Rahuri jurisdiction (Maharashtra)",
        "scope_level": "variety_specific",
        "applicable_varieties": ["Swati (RSV 9R/SPV 504)"],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (9, 15),   # 15 September
        "window_end": (10, 15),    # 15 October
        "window_label": "15 Sep - 15 Oct",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri",
        "document_title": "Improved / Hybrid Varieties of Sorghum (MPKV Rahuri)",
        "url": MPKV_SORGHUM_URL,
        "section_or_page": "Page 1 — Swati (RSV 9R/SPV 504)",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "Swati (RSV 9R/SPV 504): 15 Sep - 15 Oct (deep soil, Rabi).",
        "condition_note": "Variety-specific MPKV guidance for Swati (RSV 9R/SPV 504).",
    },
    {
        "rule_id": "MPKV-SORGHUM-M35-1-RAINFED",
        "crop": "rabi_jowar",
        "district": "Pune",
        "geographic_scope": "MPKV Rahuri jurisdiction (Maharashtra)",
        "scope_level": "variety_specific",
        "applicable_varieties": ["M-35-1"],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (9, 16),   # 2nd fortnight of September
        "window_end": (10, 31),    # 2nd fortnight of October
        "window_label": "16 Sep - 31 Oct (2nd fortnight Sep - 2nd fortnight Oct)",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri",
        "document_title": "Improved / Hybrid Varieties of Sorghum (MPKV Rahuri)",
        "url": MPKV_SORGHUM_URL,
        "section_or_page": "Page 1 — M-35-1",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "M-35-1 (medium deep, dry rainfed): 2nd fortnight of Sep to 2nd fortnight of Oct.",
        "condition_note": "Variety-specific MPKV guidance for M-35-1 under dry rainfed conditions.",
    },
    {
        "rule_id": "CRIDA-PUNE-1.12-SORGHUM-IRRIGATED",
        "crop": "rabi_jowar",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "assured_irrigation",
        "window_start": (10, 15),  # 15 October
        "window_end": (10, 30),    # 30 October
        "window_label": "15 Oct - 30 Oct",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": False,
        "variety_notes": "CRIDA Section 1.12 calendar gives district-level irrigated dates (no variety specified).",
        "condition_note": "Irrigated rabi sorghum sowing window in Pune.",
    },
    {
        "rule_id": "CRIDA-PUNE-1.12-CHICKPEA-RAINFED",
        "crop": "chickpea",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (10, 20),  # 20 October
        "window_end": (11, 10),    # 10 November
        "window_label": "20 Oct - 10 Nov",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": False,
        "variety_notes": "CRIDA Pune contingency tables (pp. 18-21) mention Vijay and Digvijay for drought contingency (not variety-restricted in Sec 1.12).",
        "condition_note": "Rainfed chickpea sowing window in Pune.",
    },
    {
        "rule_id": "MPKV-CHICKPEA-RAINFED",
        "crop": "chickpea",
        "district": "Pune",
        "geographic_scope": "Western Maharashtra / Maharashtra",
        "scope_level": "variety_specific",
        "applicable_varieties": ["Chickpea-Vikas", "Chickpea-Vishwas"],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (9, 20),   # 20 September
        "window_end": (10, 10),    # 10 October
        "window_label": "20 Sep - 10 Oct",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri",
        "document_title": "Improved / Hybrid Varieties of Chickpea (MPKV Rahuri)",
        "url": MPKV_CHICKPEA_URL,
        "section_or_page": "Page 1 — Chickpea-Vikas / Chickpea-Vishwas",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "Rainfed window applies to Chickpea-Vikas (Western Maharashtra) and Chickpea-Vishwas.",
        "condition_note": "MPKV variety-specific rainfed chickpea window (20 Sep - 10 Oct) for Vikas and Vishwas.",
    },
    {
        "rule_id": "CRIDA-PUNE-1.12-CHICKPEA-IRRIGATED-BLANK",
        "crop": "chickpea",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "assured_irrigation",
        "window_start": None,
        "window_end": None,
        "window_label": "Blank cell in CRIDA Section 1.12",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": True,
        "variety_notes": "",
        "condition_note": (
            "The Pune calendar (CRIDA Section 1.12) gives no irrigated chickpea window (blank cell); "
            "a blank cell does not establish unsuitability."
        ),
    },
    {
        "rule_id": "MPKV-CHICKPEA-IRRIGATED",
        "crop": "chickpea",
        "district": "Pune",
        "geographic_scope": "Western Maharashtra / Maharashtra",
        "scope_level": "variety_specific",
        "applicable_varieties": ["Chickpea-Vikas", "Chickpea-Vishwas"],
        "season": "rabi",
        "irrigation_regime": "assured_irrigation",
        "window_start": (10, 20),  # 20 October
        "window_end": (11, 10),    # 10 November
        "window_label": "20 Oct - 10 Nov",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri",
        "document_title": "Improved / Hybrid Varieties of Chickpea (MPKV Rahuri)",
        "url": MPKV_CHICKPEA_URL,
        "section_or_page": "Page 1 — Chickpea-Vikas / Chickpea-Vishwas",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "Documented specifically for Chickpea-Vikas (Western Maharashtra) and Chickpea-Vishwas (responsive to irrigation).",
        "condition_note": "MPKV irrigated sowing window (20 Oct - 10 Nov) applies specifically to Chickpea-Vikas and Chickpea-Vishwas.",
    },
    {
        "rule_id": "CRIDA-PUNE-1.12-WHEAT-RAINFED",
        "crop": "wheat",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (10, 15),  # 15 October
        "window_end": (11, 15),    # 15 November
        "window_label": "15 Oct - 15 Nov",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": False,
        "variety_notes": "CRIDA Pune contingency table (p. 19) names wheat varieties Triambak and Tapovan.",
        "condition_note": (
            "Listed under Rabi-Rainfed in CRIDA Section 1.12, though Page 7 area table "
            "shows wheat in Pune is predominantly irrigated."
        ),
    },
    {
        "rule_id": "MPKV-WHEAT-N5439-RAINFED",
        "crop": "wheat",
        "district": "Pune",
        "geographic_scope": "Peninsular Zone (rainfed)",
        "scope_level": "variety_specific",
        "applicable_varieties": ["N-5439"],
        "season": "rabi",
        "irrigation_regime": "rainfed",
        "window_start": (10, 16),  # Second fortnight of October
        "window_end": (10, 31),
        "window_label": "16 Oct - 31 Oct (2nd fortnight Oct)",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri (ARS Niphad)",
        "document_title": "Improved / Hybrid Varieties of Wheat (MPKV Rahuri)",
        "url": MPKV_WHEAT_URL,
        "section_or_page": "Page 1 — N-5439",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "N-5439 (Triticum aestivum): rainfed, medium soil, drought and heat tolerant.",
        "condition_note": "Variety-specific rainfed wheat window for N-5439.",
    },
    {
        "rule_id": "CRIDA-PUNE-1.12-WHEAT-IRRIGATED",
        "crop": "wheat",
        "district": "Pune",
        "geographic_scope": "Pune district, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": "assured_irrigation",
        "window_start": (10, 15),  # 15 October
        "window_end": (11, 15),    # 15 November
        "window_label": "15 Oct - 15 Nov",
        "rule_type": "recurring_calendar",
        "publisher": "ICAR-CRIDA / MPKV Rahuri",
        "document_title": "Agriculture Contingency Plan for District: Pune",
        "url": CRIDA_PUNE_URL,
        "section_or_page": "Section 1.12 (Page 7)",
        "publication_date": "Unknown (not printed in document; SAO data 2010-11)",
        "is_blank_in_source": False,
        "variety_notes": "CRIDA Pune contingency table (p. 19) names wheat varieties Triambak and Tapovan.",
        "condition_note": "Irrigated wheat sowing window in CRIDA Section 1.12.",
    },
    {
        "rule_id": "MPKV-WHEAT-NI5643-IRRIGATED-TIMELY",
        "crop": "wheat",
        "district": "Pune",
        "geographic_scope": "Maharashtra State (timely sown irrigated)",
        "scope_level": "variety_specific",
        "applicable_varieties": ["NI-5643"],
        "season": "rabi",
        "irrigation_regime": "assured_irrigation",
        "window_start": (11, 1),   # 1st fortnight of November
        "window_end": (11, 15),
        "window_label": "1 Nov - 15 Nov (1st fortnight Nov)",
        "rule_type": "recurring_calendar",
        "publisher": "MPKV Rahuri (ARS Niphad)",
        "document_title": "Improved / Hybrid Varieties of Wheat (MPKV Rahuri)",
        "url": MPKV_WHEAT_URL,
        "section_or_page": "Page 1 — NI-5643",
        "publication_date": "Unknown (not printed in document)",
        "is_blank_in_source": False,
        "variety_notes": "NI-5643 (Triticum aestivum): timely sown irrigated conditions of Maharashtra State.",
        "condition_note": "Variety-specific timely irrigated wheat window (1st fortnight of November) for NI-5643.",
    },
]


def _round_coords(coords: Any) -> Any:
    if isinstance(coords, (list, tuple)):
        if coords and isinstance(coords[0], (int, float)):
            return [round(float(coords[0]), 6), round(float(coords[1]), 6)]
        return [_round_coords(c) for c in coords]
    return coords


def compute_field_identifier(
    polygon_geojson: Optional[dict],
    base_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Derive a stable geometry-based field ID plus authoritative area and sanity metadata."""
    clean_base = (base_label or "Selected Field").strip()
    if not polygon_geojson:
        return {
            "field_id": "FLD-NONE",
            "field_label": clean_base,
            "readable_field_label": clean_base,
            "area_m2": 0.0,
            "area_ha": 0.0,
            "area_hectares": 0.0,
            "area_km2": 0.0,
            "area_method": None,
            "bbox_width_m": 0.0,
            "bbox_height_m": 0.0,
            "bbox_area_m2": 0.0,
            "bbox_fill_ratio": 0.0,
            "bounds": None,
            "centroid_lat": None,
            "centroid_lon": None,
            "geometry_valid": False,
            "geometry_validation_passed": False,
            "geometry_validation_errors": ["No field boundary selected."],
            "geometry_warnings": [],
            "crs_status": "none",
        }

    field_id = canonical_field_id(polygon_geojson)

    val = validate_field_geometry(
        polygon_geojson,
        min_area_ha=PILOT_MIN_AREA_HA,
        max_area_ha=PILOT_MAX_AREA_HA,
        warn_max_area_ha=PILOT_WARN_MAX_AREA_HA,
        restrict_to_maharashtra=False,
    )

    area_ha = val.get("area_ha")
    if val["geometry_valid"] and area_ha is not None:
        readable = f"{clean_base} ({field_id}, {format_area_ha(area_ha)})"
    else:
        readable = f"{clean_base} ({field_id}, invalid geometry)"

    return {
        "field_id": field_id,
        "field_label": clean_base,
        "readable_field_label": readable,
        "area_m2": val.get("area_m2"),
        "area_ha": area_ha,
        "area_hectares": area_ha,
        "area_km2": val.get("area_km2"),
        "area_method": val.get("area_method"),
        "bbox_width_m": val.get("bbox_width_m"),
        "bbox_height_m": val.get("bbox_height_m"),
        "bbox_area_m2": val.get("bbox_area_m2"),
        "bbox_fill_ratio": val.get("bbox_fill_ratio"),
        "bounds": val.get("bounds"),
        "centroid_lat": val.get("centroid_lat"),
        "centroid_lon": val.get("centroid_lon"),
        "geometry_valid": val["geometry_valid"],
        "geometry_validation_passed": val["validation_passed"],
        "geometry_validation_errors": val["validation_errors"],
        "geometry_warnings": val["geometry_warnings"],
        "crs_status": val["crs_status"],
    }


def _in_mmdd_window(d: date, start_mmdd: Tuple[int, int], end_mmdd: Tuple[int, int]) -> bool:
    cur = (d.month, d.day)
    if start_mmdd <= end_mmdd:
        return start_mmdd <= cur <= end_mmdd
    return cur >= start_mmdd or cur <= end_mmdd


def verify_pune_pilot_district(polygon_geojson: Optional[dict]) -> Tuple[bool, str, str]:
    """Strictly verify that the polygon lies in Pune district (no nearest-match fallback)."""
    if not polygon_geojson:
        return False, "Unknown", "No field boundary selected."
    try:
        geom = polygon_from_geojson(polygon_geojson)
        if geom.is_empty or not geom.is_valid:
            return False, "Unknown", "Invalid or empty field geometry; cannot verify district."
        minx, miny, maxx, maxy = geom.bounds
        if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0 and -90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
            return False, "Unknown", "Coordinates outside WGS84 geographic range; cannot verify district."
        centroid = geom.centroid
    except Exception:
        return False, "Unknown", "Invalid field geometry; cannot verify district."

    raw_district = districts_mod.locate_district(polygon_geojson)
    if not raw_district or "nearest match" in raw_district.lower() or raw_district == "Unknown":
        return (
            False,
            raw_district or "Unknown",
            "District is uncertain; pilot pre-sowing rules apply only to confirmed Pune district fields.",
        )

    in_pune_bbox = box(*districts_mod.DISTRICTS["Pune"]).contains(centroid)
    if raw_district != PILOT_DISTRICT or not in_pune_bbox:
        return (
            False,
            raw_district,
            f"Field resolves to {raw_district}. The current pre-sowing pilot covers Pune district only.",
        )

    return True, PILOT_DISTRICT, "Confirmed Pune district field."


def filter_applicable_bulletins(
    bulletins: Optional[List[Dict[str, Any]]],
    sowing_date: date,
    decision_date: date,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Separate active dated bulletins from excluded ones (future-dated or out-of-window)."""
    active: List[Dict[str, Any]] = []
    excluded: List[Dict[str, Any]] = []
    for b in (bulletins or []):
        pub_raw = b.get("publication_date")
        vf_raw = b.get("valid_from")
        vt_raw = b.get("valid_to")
        try:
            pub_d = date.fromisoformat(str(pub_raw)[:10]) if pub_raw else None
            vf_d = date.fromisoformat(str(vf_raw)[:10]) if vf_raw else None
            vt_d = date.fromisoformat(str(vt_raw)[:10]) if vt_raw else None
        except ValueError:
            excluded.append({**b, "exclusion_reason": "Malformed bulletin dates."})
            continue

        if pub_d is not None and pub_d > decision_date:
            excluded.append({
                **b,
                "exclusion_reason": f"Issued {pub_d.isoformat()} after planning decision date {decision_date.isoformat()}.",
            })
            continue
        if vf_d is not None and sowing_date < vf_d:
            excluded.append({
                **b,
                "exclusion_reason": f"Sowing date {sowing_date.isoformat()} precedes bulletin validity ({vf_d.isoformat()}).",
            })
            continue
        if vt_d is not None and sowing_date > vt_d:
            excluded.append({
                **b,
                "exclusion_reason": f"Sowing date {sowing_date.isoformat()} is after bulletin validity ({vt_d.isoformat()}).",
            })
            continue
        active.append(b)
    return active, excluded


def _evaluate_crop_regime(
    crop: str,
    sowing_date: date,
    regime: str,
    rules: List[Dict[str, Any]],
    baseline_calendar_only: bool = False,
    selected_variety: str = "Unknown",
) -> Dict[str, Any]:
    """Evaluate a single (crop, regime, variety) tuple cleanly respecting rule scope."""
    norm_var = (selected_variety or "Unknown").strip()
    is_var_known = norm_var.lower() not in ("", "unknown")

    matching = [
        r for r in rules
        if r["crop"] == crop and r["irrigation_regime"] == regime
        and (not baseline_calendar_only or "CRIDA-" in r["rule_id"])
    ]

    district_non_blank = [
        r for r in matching
        if r.get("scope_level") == "district_general" and not r.get("is_blank_in_source") and r.get("window_start")
    ]
    blank_rules = [r for r in matching if r.get("is_blank_in_source")]
    variety_specific_rules = [
        r for r in matching
        if r.get("scope_level") == "variety_specific" and not r.get("is_blank_in_source") and r.get("window_start")
    ]

    # Only apply variety-specific rules if the farmer selected that documented variety
    applicable_var_rules = (
        [r for r in variety_specific_rules if norm_var in r.get("applicable_varieties", [])]
        if is_var_known
        else []
    )
    applicable_non_blank = district_non_blank + applicable_var_rules

    # Conditional narrower guidance when variety is Unknown or out-of-scope
    conditional_notes: List[str] = []
    out_of_scope_notes: List[str] = []
    if not applicable_var_rules and variety_specific_rules:
        if not is_var_known:
            for vr in variety_specific_rules:
                v_names = " and ".join(vr["applicable_varieties"])
                v_fits = _in_mmdd_window(sowing_date, vr["window_start"], vr["window_end"])
                fit_verb = "fits" if v_fits else "falls outside the window for"
                conditional_notes.append(
                    f"The additional {vr['publisher']} window ({vr['window_label']}) {fit_verb} {v_names} on this date."
                )
        else:
            for vr in variety_specific_rules:
                v_names = " and ".join(vr["applicable_varieties"])
                out_of_scope_notes.append(
                    f"The additional {vr['publisher']} window ({vr['window_label']}) is documented only for {v_names}, "
                    f"so it does not apply to selected variety '{norm_var}'."
                )

    if not applicable_non_blank:
        if blank_rules:
            src = blank_rules[0]
            cond_parts = [f"The Pune calendar ({src['section_or_page']}) gives no {regime.replace('_', ' ')} window (blank cell)."]
            if conditional_notes:
                cond_parts.extend(conditional_notes)
            elif out_of_scope_notes:
                cond_parts.extend(out_of_scope_notes)

            lim_parts = ["A blank table cell in ICAR-CRIDA Section 1.12 is an evidence gap and does not establish unsuitability."]
            if out_of_scope_notes:
                lim_parts.extend(out_of_scope_notes)

            return {
                "status": "Insufficient guidance",
                "deciding_condition": " ".join(cond_parts),
                "limitations": " ".join(lim_parts),
                "sources": [src],
                "conditional_sources": variety_specific_rules if not is_var_known else [],
                "variety_could_resolve": bool(variety_specific_rules) and not is_var_known,
            }
        return {
            "status": "Insufficient guidance",
            "deciding_condition": f"No documented rule for {MAHARASHTRA_CROP_LABELS.get(crop, crop)} ({regime.replace('_', ' ')}).",
            "limitations": "Source is silent for this crop and irrigation regime.",
            "sources": [],
            "conditional_sources": [],
            "variety_could_resolve": False,
        }

    eval_outcomes = [(r, _in_mmdd_window(sowing_date, r["window_start"], r["window_end"])) for r in applicable_non_blank]
    fits_list = [r for r, fits in eval_outcomes if fits]
    outside_list = [r for r, fits in eval_outcomes if not fits]

    if fits_list and outside_list:
        r_fit = fits_list[0]
        r_out = outside_list[0]
        lim = (
            f"Sources differ for this field, regime, and variety ({norm_var}): "
            f"{r_fit['publisher']} ({r_fit['geographic_scope']}, {r_fit['section_or_page']}) gives {r_fit['window_label']} (fits {sowing_date.strftime('%d %b')}), "
            f"whereas {r_out['publisher']} ({r_out['geographic_scope']}, {r_out['section_or_page']}) gives {r_out['window_label']} (outside)."
        )
        return {
            "status": "Sources differ",
            "deciding_condition": (
                f"{r_fit['publisher']}: {r_fit['window_label']} (fits) vs. "
                f"{r_out['publisher']}: {r_out['window_label']} (outside)."
            ),
            "limitations": lim,
            "sources": applicable_non_blank + blank_rules,
            "conditional_sources": [],
            "variety_could_resolve": False,
        }

    all_fit = bool(fits_list) and not outside_list
    primary = applicable_non_blank[0]
    limitations: List[str] = []
    if blank_rules and applicable_var_rules:
        limitations.append(
            f"The Pune calendar (CRIDA {blank_rules[0]['section_or_page']}) gives no irrigated window (blank cell); "
            f"window is supplied specifically for {norm_var} by {applicable_var_rules[0]['publisher']} "
            f"({applicable_var_rules[0]['geographic_scope']}, {applicable_var_rules[0]['section_or_page']})."
        )
    if conditional_notes:
        limitations.extend(conditional_notes)
    if out_of_scope_notes:
        limitations.extend(out_of_scope_notes)

    variety_suffix = f" for {norm_var}" if applicable_var_rules else ""
    if all_fit:
        status = "Fits the documented sowing window"
        if len(applicable_non_blank) == 1:
            cond = f"{sowing_date.strftime('%d %b')} falls within {primary['window_label']} ({regime.replace('_', ' ')}{variety_suffix})."
        else:
            cond = (
                f"{sowing_date.strftime('%d %b')} fits all applicable windows{variety_suffix}: "
                + "; ".join(f"{r['publisher']} ({r['window_label']})" for r in applicable_non_blank)
                + "."
            )
    else:
        status = "Outside the documented window"
        if len(applicable_non_blank) == 1:
            cond = f"{sowing_date.strftime('%d %b')} is outside {primary['window_label']} ({regime.replace('_', ' ')}{variety_suffix})."
        else:
            cond = (
                f"{sowing_date.strftime('%d %b')} is outside all applicable windows{variety_suffix}: "
                + "; ".join(f"{r['publisher']} ({r['window_label']})" for r in applicable_non_blank)
                + "."
            )

    # Check if knowing a narrower variety could flip this district result
    variety_could_resolve = False
    if not is_var_known and variety_specific_rules:
        for vr in variety_specific_rules:
            v_fits = _in_mmdd_window(sowing_date, vr["window_start"], vr["window_end"])
            if v_fits != all_fit:
                variety_could_resolve = True
                break

    return {
        "status": status,
        "deciding_condition": cond,
        "limitations": " ".join(limitations) if limitations else "Calendar window only; verify seedbed readiness.",
        "sources": applicable_non_blank + blank_rules,
        "conditional_sources": variety_specific_rules if (not is_var_known and variety_specific_rules) else [],
        "variety_could_resolve": variety_could_resolve,
    }


def _format_source_record(s: Dict[str, Any], is_conditional: bool = False) -> Dict[str, Any]:
    return {
        "rule_id": s["rule_id"],
        "publisher": s["publisher"],
        "title": s["document_title"],
        "geographic_scope": s["geographic_scope"],
        "scope_level": s.get("scope_level", "district_general"),
        "applicable_varieties": list(s.get("applicable_varieties", [])),
        "section": s["section_or_page"],
        "url": s["url"],
        "publication_date": s["publication_date"],
        "window_label": s["window_label"],
        "rule_type": s["rule_type"],
        "is_blank_in_source": s.get("is_blank_in_source", False),
        "is_conditional_narrower": is_conditional,
    }


def evaluate_pune_rabi_plan(
    polygon_geojson: Optional[dict],
    sowing_date: date,
    target_season: str = "rabi",
    irrigation: str = "unknown",
    soil_moisture: Optional[str] = None,
    decision_date: Optional[date] = None,
    bulletins: Optional[List[Dict[str, Any]]] = None,
    baseline_calendar_only: bool = False,
    varieties: Optional[Dict[str, str]] = None,
    field_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate pre-sowing suitability for rabi jowar, chickpea, and wheat in Pune."""
    eff_decision_date = decision_date or date.today()
    norm_season = (target_season or "rabi").strip().lower()
    norm_irrig = (irrigation or "unknown").strip().lower()
    if norm_irrig in ("irrigated", "assured", "assured irrigation", "assured_irrigation"):
        norm_irrig = "assured_irrigation"
    elif norm_irrig not in ("rainfed", "assured_irrigation"):
        norm_irrig = "unknown"

    norm_varieties = {c: (varieties or {}).get(c, "Unknown") or "Unknown" for c in PILOT_CROPS}
    field_meta = compute_field_identifier(polygon_geojson, base_label=field_label)
    source_mode = "baseline_crida_only" if baseline_calendar_only else "crida_plus_mpkv"
    is_pune, district_name, district_msg = verify_pune_pilot_district(polygon_geojson)

    base_plan: Dict[str, Any] = {
        **field_meta,
        "in_pilot": False,
        "in_pune_pilot": is_pune,
        "district": district_name,
        "target_season": norm_season,
        "sowing_date": sowing_date.isoformat(),
        "decision_date": eff_decision_date.isoformat(),
        "irrigation": norm_irrig,
        "soil_moisture": soil_moisture,
        "baseline_calendar_only": baseline_calendar_only,
        "source_mode": source_mode,
        "varieties": norm_varieties,
        "candidates": [],
        "next_question": None,
        "active_bulletins": [],
        "excluded_bulletins": [],
        "offline_only": True,
    }

    if not field_meta["geometry_validation_passed"]:
        return {
            **base_plan,
            "pilot_message": " ".join(field_meta["geometry_validation_errors"]) or "Invalid field geometry.",
        }

    if not is_pune:
        return {
            **base_plan,
            "pilot_message": district_msg,
        }

    if norm_season != PILOT_SEASON:
        return {
            **base_plan,
            "pilot_message": (
                f"Selected target season is '{norm_season}'. The Pune pre-sowing pilot "
                "currently covers Rabi crops (Rabi Jowar, Chickpea, Wheat) only."
            ),
        }

    active_bulletins, excluded_bulletins = filter_applicable_bulletins(
        bulletins, sowing_date=sowing_date, decision_date=eff_decision_date
    )

    candidates: List[Dict[str, Any]] = []
    irrigation_sensitive_crops: List[str] = []
    variety_sensitive_crops: List[str] = []

    for crop in PILOT_CROPS:
        sel_var = norm_varieties[crop]
        if norm_irrig in ("rainfed", "assured_irrigation"):
            eval_res = _evaluate_crop_regime(
                crop, sowing_date, norm_irrig, PUNE_RABI_RULES,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            if eval_res["variety_could_resolve"]:
                variety_sensitive_crops.append(CROP_LABELS[crop])
                missing = f"Intended {CROP_LABELS[crop]} variety (if sowing a variety covered by MPKV guidance)"
            elif eval_res["status"] == "Insufficient guidance":
                missing = f"No documented irrigated/rainfed window applies cleanly ({sel_var})."
            elif norm_irrig == "rainfed":
                missing = "Field soil moisture / germination readiness"
            else:
                missing = "None for calendar check"
        else:
            rf = _evaluate_crop_regime(
                crop, sowing_date, "rainfed", PUNE_RABI_RULES,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            ir = _evaluate_crop_regime(
                crop, sowing_date, "assured_irrigation", PUNE_RABI_RULES,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            cond_srcs = rf["conditional_sources"] + [s for s in ir["conditional_sources"] if s not in rf["conditional_sources"]]
            if rf["status"] == ir["status"]:
                eval_res = {
                    "status": rf["status"],
                    "deciding_condition": (
                        f"Same under both regimes — Rainfed: {rf['deciding_condition']} | "
                        f"Irrigated: {ir['deciding_condition']}"
                    ),
                    "limitations": " ".join(dict.fromkeys(x for x in (rf["limitations"], ir["limitations"]) if x)),
                    "sources": rf["sources"] + [s for s in ir["sources"] if s not in rf["sources"]],
                    "conditional_sources": cond_srcs,
                    "variety_could_resolve": rf["variety_could_resolve"] or ir["variety_could_resolve"],
                }
                missing = "None (irrigation regime does not change date-window result)"
            else:
                irrigation_sensitive_crops.append(CROP_LABELS[crop])
                eval_res = {
                    "status": "Depends on irrigation or moisture",
                    "deciding_condition": (
                        f"Rainfed -> {rf['status']} ({rf['deciding_condition']}) | "
                        f"Irrigated -> {ir['status']} ({ir['deciding_condition']})"
                    ),
                    "limitations": "Published answer changes with your irrigation regime (rainfed vs. assured irrigation).",
                    "sources": rf["sources"] + [s for s in ir["sources"] if s not in rf["sources"]],
                    "conditional_sources": cond_srcs,
                    "variety_could_resolve": rf["variety_could_resolve"] or ir["variety_could_resolve"],
                }
                missing = "Irrigation regime (rainfed vs. assured irrigation)"

        varieties_notes: List[str] = []
        for s in eval_res["sources"] + eval_res.get("conditional_sources", []):
            vn = s.get("variety_notes")
            if vn and vn not in varieties_notes:
                varieties_notes.append(vn)

        src_links: List[Dict[str, Any]] = []
        seen_ids = set()
        for s in eval_res["sources"]:
            if s["rule_id"] not in seen_ids:
                seen_ids.add(s["rule_id"])
                src_links.append(_format_source_record(s, is_conditional=False))
        for s in eval_res.get("conditional_sources", []):
            if s["rule_id"] not in seen_ids:
                seen_ids.add(s["rule_id"])
                src_links.append(_format_source_record(s, is_conditional=True))

        why_record = {
            "field_id": field_meta["field_id"],
            "sowing_date": sowing_date.isoformat(),
            "decision_date": eff_decision_date.isoformat(),
            "source_mode": source_mode,
            "irrigation_assumption": norm_irrig.replace("_", " "),
            "variety_assumption": sel_var,
            "status": eval_res["status"],
            "deciding_condition": eval_res["deciding_condition"],
            "limitation": eval_res["limitations"],
            "applicable_windows": src_links,
            "variety_guidance": " ".join(varieties_notes) if varieties_notes else "No variety-specific note attached.",
        }

        candidates.append({
            "crop_key": crop,
            "crop": CROP_LABELS[crop],
            "selected_variety": sel_var,
            "status": eval_res["status"],
            "deciding_condition": eval_res["deciding_condition"],
            "missing_info": missing,
            "limitations": eval_res["limitations"],
            "variety_guidance": why_record["variety_guidance"],
            "sources": src_links,
            "why_this_result": why_record,
        })

    questions: List[str] = []
    if norm_irrig == "unknown" and irrigation_sensitive_crops:
        questions.append(
            "Does this field have assured irrigation or is it rainfed? "
            f"(Changes result for: {', '.join(irrigation_sensitive_crops)}.)"
        )
    if variety_sensitive_crops and not baseline_calendar_only:
        questions.append(
            "Which crop variety do you plan to sow (or is it Unknown)? "
            f"(Narrower MPKV guidance could resolve or refine: {', '.join(variety_sensitive_crops)}.)"
        )
    next_question = " ".join(questions) if questions else None

    return {
        **base_plan,
        "in_pilot": True,
        "district": PILOT_DISTRICT,
        "pilot_message": "Pune district Rabi pilot rules applied (offline verified rules).",
        "candidates": candidates,
        "next_question": next_question,
        "active_bulletins": active_bulletins,
        "excluded_bulletins": excluded_bulletins,
    }


def verify_maharashtra_district(polygon_geojson: Optional[dict]) -> Tuple[bool, str, str]:
    """Verify polygon lies inside a valid Maharashtra district (no nearest-match fallback outside state)."""
    if not polygon_geojson:
        return False, "Unknown", "No field boundary selected."
    try:
        geom = polygon_from_geojson(polygon_geojson)
        if geom.is_empty or not geom.is_valid:
            return False, "Unknown", "Invalid or empty field geometry; cannot verify district."
        minx, miny, maxx, maxy = geom.bounds
        if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0 and -90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
            return False, "Unknown", "Coordinates outside WGS84 geographic range; cannot verify district."
        centroid = geom.centroid
    except Exception:
        return False, "Unknown", "Invalid field geometry; cannot verify district."

    min_lon, min_lat, max_lon, max_lat = config_mod.MAHARASHTRA_BBOX
    if not (min_lon <= centroid.x <= max_lon and min_lat <= centroid.y <= max_lat):
        return (
            False,
            "Outside Maharashtra",
            "Field coordinates fall outside Maharashtra; statewide Rabi rules apply to Maharashtra districts only.",
        )

    raw_district = districts_mod.locate_district(polygon_geojson)
    if not raw_district or "nearest match" in raw_district.lower() or raw_district == "Unknown":
        return (
            False,
            raw_district or "Unknown",
            "District is uncertain; cannot verify Maharashtra district coverage.",
        )

    if raw_district not in DISTRICT_METADATA:
        return (
            False,
            raw_district,
            f"Resolved district '{raw_district}' is not in the 36-district Maharashtra table.",
        )

    in_state_bbox = any(box(*bbox).contains(centroid) for bbox in districts_mod.DISTRICTS.values())
    if not in_state_bbox and not box(*districts_mod.DISTRICTS.get(raw_district, (0, 0, 0, 0))).contains(centroid):
        return (
            False,
            raw_district,
            f"Field centroid ({centroid.y:.3f}, {centroid.x:.3f}) falls outside confirmed Maharashtra district bounds.",
        )

    return True, raw_district, f"Confirmed {raw_district} district field."


def evaluate_maharashtra_rabi_plan(
    polygon_geojson: Optional[dict],
    sowing_date: date,
    target_season: str = "rabi",
    irrigation: str = "unknown",
    soil_moisture: Optional[str] = None,
    decision_date: Optional[date] = None,
    bulletins: Optional[List[Dict[str, Any]]] = None,
    baseline_calendar_only: bool = False,
    varieties: Optional[Dict[str, str]] = None,
    field_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate pre-sowing Rabi sowing-window guidance for any of the 36 Maharashtra districts."""
    in_mh, dist_name, dist_msg = verify_maharashtra_district(polygon_geojson)
    from utils.maharashtra_kharif_rules import CROPS, kharif_rules
    kharif = (target_season or "rabi").strip().lower() == "kharif"
    if in_mh and dist_name == PILOT_DISTRICT and not kharif:
        pune_res = evaluate_pune_rabi_plan(
            polygon_geojson=polygon_geojson,
            sowing_date=sowing_date,
            target_season=target_season,
            irrigation=irrigation,
            soil_moisture=soil_moisture,
            decision_date=decision_date,
            bulletins=bulletins,
            baseline_calendar_only=baseline_calendar_only,
            varieties=varieties,
            field_label=field_label,
        )
        pune_res["region"] = DISTRICT_METADATA["Pune"]["region"]
        pune_res["sau"] = DISTRICT_METADATA["Pune"]["sau"]
        pune_res["district_covered"] = True
        pune_res["in_maharashtra"] = True
        return pune_res

    eff_decision_date = decision_date or date.today()
    norm_season = (target_season or "rabi").strip().lower()
    norm_irrig = (irrigation or "unknown").strip().lower()
    if norm_irrig in ("irrigated", "assured", "assured irrigation", "assured_irrigation"):
        norm_irrig = "assured_irrigation"
    elif norm_irrig not in ("rainfed", "assured_irrigation"):
        norm_irrig = "unknown"

    field_meta = compute_field_identifier(polygon_geojson, base_label=field_label)
    dist_meta = DISTRICT_METADATA.get(dist_name, {})
    region_name = dist_meta.get("region", "Unknown")
    sau_name = dist_meta.get("sau", "Unknown")
    in_mpkv_scope = not kharif and dist_name in MPKV_JURISDICTION_DISTRICTS
    source_mode = (
        "baseline_crida_only"
        if (baseline_calendar_only or not in_mpkv_scope)
        else "crida_plus_mpkv"
    )

    base_plan: Dict[str, Any] = {
        **field_meta,
        "in_pilot": False,
        "in_pune_pilot": False,
        "in_maharashtra": in_mh,
        "district_covered": False,
        "district": dist_name,
        "region": region_name,
        "sau": sau_name,
        "target_season": norm_season,
        "sowing_date": sowing_date.isoformat(),
        "decision_date": eff_decision_date.isoformat(),
        "irrigation": norm_irrig,
        "soil_moisture": soil_moisture,
        "baseline_calendar_only": baseline_calendar_only,
        "source_mode": source_mode,
        "varieties": dict(varieties or {}),
        "candidates": [],
        "next_question": None,
        "active_bulletins": [],
        "excluded_bulletins": [],
        "offline_only": True,
    }

    if not field_meta["geometry_validation_passed"]:
        return {
            **base_plan,
            "pilot_message": " ".join(field_meta["geometry_validation_errors"]) or "Invalid field geometry.",
        }

    if not in_mh:
        return {**base_plan, "pilot_message": dist_msg}

    if norm_season not in (PILOT_SEASON, "kharif"):
        return {
            **base_plan,
            "pilot_message": (
                f"Selected target season is '{norm_season}'. Pre-sowing planning currently covers "
                "Rabi crop sowing windows only."
            ),
        }

    if kharif and not kharif_rules(dist_name):
        return {**base_plan, "pilot_message": f"Evidence gap: no verified Kharif window encoded for {dist_name}."}
    if not kharif and not dist_meta.get("covered"):
        return {
            **base_plan,
            "pilot_message": (
                f"Resolved district: {dist_name} ({region_name}) — Evidence gap: "
                f"{dist_meta.get('gap_reason') or 'No documented Rabi Section 1.12 rules.'}"
            ),
        }

    active_bulletins, excluded_bulletins = filter_applicable_bulletins(
        bulletins, sowing_date=sowing_date, decision_date=eff_decision_date
    )

    dist_rules = kharif_rules(dist_name) if kharif else get_rules_for_district(
        dist_name,
        pune_rules=PUNE_RABI_RULES,
        baseline_calendar_only=baseline_calendar_only,
    )
    dist_crops = list(CROPS) if kharif else get_district_crops(dist_name, PUNE_RABI_RULES)
    norm_varieties = {c: (varieties or {}).get(c, "Unknown") or "Unknown" for c in dist_crops}
    base_plan["varieties"] = norm_varieties

    candidates: List[Dict[str, Any]] = []
    irrigation_sensitive_crops: List[str] = []
    variety_sensitive_crops: List[str] = []

    for crop in dist_crops:
        crop_lbl = CROPS[crop] if kharif else MAHARASHTRA_CROP_LABELS.get(crop, crop)
        sel_var = norm_varieties[crop]
        if norm_irrig in ("rainfed", "assured_irrigation"):
            eval_res = _evaluate_crop_regime(
                crop, sowing_date, norm_irrig, dist_rules,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            if eval_res["variety_could_resolve"]:
                variety_sensitive_crops.append(crop_lbl)
                missing = f"Intended {crop_lbl} variety (if sowing a variety covered by MPKV guidance)"
            elif eval_res["status"] == "Insufficient guidance":
                missing = f"No documented {norm_irrig.replace('_', ' ')} window in {dist_name} CRIDA Section 1.12."
            elif norm_irrig == "rainfed":
                missing = "Field soil moisture / germination readiness"
            else:
                missing = "None for calendar check"
        else:
            rf = _evaluate_crop_regime(
                crop, sowing_date, "rainfed", dist_rules,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            ir = _evaluate_crop_regime(
                crop, sowing_date, "assured_irrigation", dist_rules,
                baseline_calendar_only=baseline_calendar_only,
                selected_variety=sel_var,
            )
            cond_srcs = rf["conditional_sources"] + [s for s in ir["conditional_sources"] if s not in rf["conditional_sources"]]
            if rf["status"] == ir["status"]:
                eval_res = {
                    "status": rf["status"],
                    "deciding_condition": (
                        f"Same under both regimes — Rainfed: {rf['deciding_condition']} | "
                        f"Irrigated: {ir['deciding_condition']}"
                    ),
                    "limitations": " ".join(dict.fromkeys(x for x in (rf["limitations"], ir["limitations"]) if x)),
                    "sources": rf["sources"] + [s for s in ir["sources"] if s not in rf["sources"]],
                    "conditional_sources": cond_srcs,
                    "variety_could_resolve": rf["variety_could_resolve"] or ir["variety_could_resolve"],
                }
                missing = "None (irrigation regime does not change date-window result)"
            else:
                irrigation_sensitive_crops.append(crop_lbl)
                eval_res = {
                    "status": "Depends on irrigation or moisture",
                    "deciding_condition": (
                        f"Rainfed -> {rf['status']} ({rf['deciding_condition']}) | "
                        f"Irrigated -> {ir['status']} ({ir['deciding_condition']})"
                    ),
                    "limitations": "Published answer changes with your irrigation regime (rainfed vs. assured irrigation).",
                    "sources": rf["sources"] + [s for s in ir["sources"] if s not in rf["sources"]],
                    "conditional_sources": cond_srcs,
                    "variety_could_resolve": rf["variety_could_resolve"] or ir["variety_could_resolve"],
                }
                missing = "Irrigation regime (rainfed vs. assured irrigation)"

        varieties_notes: List[str] = []
        for s in eval_res["sources"] + eval_res.get("conditional_sources", []):
            vn = s.get("variety_notes")
            if vn and vn not in varieties_notes:
                varieties_notes.append(vn)

        src_links: List[Dict[str, Any]] = []
        seen_ids = set()
        for s in eval_res["sources"]:
            if s["rule_id"] not in seen_ids:
                seen_ids.add(s["rule_id"])
                src_links.append(_format_source_record(s, is_conditional=False))
        for s in eval_res.get("conditional_sources", []):
            if s["rule_id"] not in seen_ids:
                seen_ids.add(s["rule_id"])
                src_links.append(_format_source_record(s, is_conditional=True))

        why_record = {
            "field_id": field_meta["field_id"],
            "sowing_date": sowing_date.isoformat(),
            "decision_date": eff_decision_date.isoformat(),
            "source_mode": source_mode,
            "irrigation_assumption": norm_irrig.replace("_", " "),
            "variety_assumption": sel_var,
            "status": eval_res["status"],
            "deciding_condition": eval_res["deciding_condition"],
            "limitation": eval_res["limitations"],
            "applicable_windows": src_links,
            "variety_guidance": " ".join(varieties_notes) if varieties_notes else "District-general CRIDA calendar rule.",
        }

        candidates.append({
            "crop_key": crop,
            "crop": crop_lbl,
            "selected_variety": sel_var,
            "status": eval_res["status"],
            "deciding_condition": eval_res["deciding_condition"],
            "missing_info": missing,
            "limitations": eval_res["limitations"],
            "variety_guidance": why_record["variety_guidance"],
            "sources": src_links,
            "why_this_result": why_record,
        })

    questions: List[str] = []
    if norm_irrig == "unknown" and irrigation_sensitive_crops:
        questions.append(
            "Does this field have assured irrigation or is it rainfed? "
            f"(Changes result for: {', '.join(irrigation_sensitive_crops)}.)"
        )
    if variety_sensitive_crops and not baseline_calendar_only and in_mpkv_scope:
        questions.append(
            "Which crop variety do you plan to sow (or is it Unknown)? "
            f"(Narrower MPKV guidance could resolve or refine: {', '.join(variety_sensitive_crops)}.)"
        )
    next_question = " ".join(questions) if questions else None

    return {
        **base_plan,
        "in_pilot": True,
        "district_covered": True,
        "district": dist_name,
        "pilot_message": f"{dist_name} ({region_name}) {norm_season.title()} rules applied ({sau_name} / ICAR-CRIDA Sec 1.12).",
        "candidates": candidates,
        "next_question": next_question,
        "active_bulletins": active_bulletins,
        "excluded_bulletins": excluded_bulletins,
    }


def _format_bbox_summary(plan: Dict[str, Any]) -> str:
    w = plan.get("bbox_width_m")
    h = plan.get("bbox_height_m")
    if w is None or h is None:
        return "N/A"
    return f"{w:,.1f} m x {h:,.1f} m"


def _format_area_summary(plan: Dict[str, Any]) -> str:
    ha = plan.get("area_ha", plan.get("area_hectares"))
    m2 = plan.get("area_m2")
    km2 = plan.get("area_km2")
    if ha is None or m2 is None:
        return "N/A (invalid geometry)"
    return f"{format_area_ha(ha)} ({m2:,.1f} m² / {km2:.6f} km²)"


def build_planning_report_markdown(plan: Dict[str, Any], field_label: Optional[str] = None) -> str:
    """Format a pre-sowing plan into a standalone Markdown report using evaluated rule records."""
    disp_field = plan.get("readable_field_label") or field_label or plan.get("field_label") or "Selected Field"
    fid = plan.get("field_id", "N/A")
    dist_lbl = plan.get("district", "District")
    src_label = (
        f"ICAR-CRIDA {dist_lbl} Section 1.12 only (Baseline)"
        if (plan.get("baseline_calendar_only") or dist_lbl not in MPKV_JURISDICTION_DISTRICTS)
        else f"ICAR-CRIDA {dist_lbl} Section 1.12 + MPKV Rahuri Variety Compendia"
    )
    area_str = _format_area_summary(plan)
    bbox_str = _format_bbox_summary(plan)
    geom_valid = plan.get("geometry_valid", False)
    in_pune = plan.get("in_pune_pilot", plan.get("in_pilot", False))
    covered = plan.get("district_covered", plan.get("in_pilot", False))

    if not plan.get("in_pilot"):
        title = (
            "Pre-Sowing Crop Plan — Geometry Validation Failed"
            if not plan.get("geometry_validation_passed", True)
            else "Pre-Sowing Crop Plan — Outside Pilot Coverage"
        )
        return (
            f"## {title}\n\n"
            f"- **Field:** {disp_field}\n"
            f"- **Field ID:** {fid}\n"
            f"- **Area:** {area_str} | **Bounding Box:** {bbox_str}\n"
            f"- **Geometry Valid:** {geom_valid} | **Covered:** {covered}\n"
            f"- **Resolved District:** {dist_lbl}\n"
            f"- **Planned Sowing Date:** {plan.get('sowing_date', '-')}\n"
            f"- **Decision Date:** {plan.get('decision_date', '-')}\n"
            f"- **Rule Sources:** {src_label}\n"
            f"- **Target Season:** {str(plan.get('target_season', '-')).title()}\n\n"
            f"**Coverage Notice:** {plan.get('pilot_message', 'Outside documented Rabi coverage.')}\n"
        )

    lines = [
        f"## Pre-Sowing Crop Plan — {plan['district']} District ({plan['target_season'].title()})",
        "",
        f"- **Field:** {disp_field}",
        f"- **Field ID:** {fid}",
        f"- **Centroid:** {plan.get('centroid_lat')}, {plan.get('centroid_lon')} | **Area:** {area_str}",
        f"- **Bounding Box:** {bbox_str} | **Geometry Valid:** {geom_valid} | **In Pune Pilot:** {in_pune}",
        f"- **District:** {plan['district']}",
        f"- **Target Season:** {plan['target_season'].title()}",
        f"- **Intended Sowing Date:** {plan['sowing_date']}",
        f"- **Decision Date:** {plan.get('decision_date', '-')}",
        f"- **Irrigation Availability:** {plan['irrigation'].replace('_', ' ').title()}",
        f"- **Rule Sources:** {src_label}",
        "- **Mode:** Offline Pre-Sowing Rule Evaluation (independent of standing-crop satellite monitoring)",
    ]
    if plan.get("geometry_warnings"):
        lines.append(f"- **Geometry Warnings:** {'; '.join(plan['geometry_warnings'])}")
    lines.extend(["", "### Candidate Crop Comparison & Explanations"])
    for c in plan["candidates"]:
        why = c["why_this_result"]
        win_lines = []
        for w in why["applicable_windows"]:
            tag = " [conditional variety scope]" if w.get("is_conditional_narrower") else ""
            win_lines.append(
                f"{w['publisher']} [{w['geographic_scope']}, {w['section']}, pub: {w['publication_date']}]{tag}: "
                f"{w['window_label']} ({w['url']})"
            )
        lines.append(
            f"- **{c['crop']}** (Variety: `{why['variety_assumption']}`) — **{c['status']}**\n"
            f"  - Sowing Date / Irrigation: {why['sowing_date']} / {why['irrigation_assumption']}\n"
            f"  - Deciding Condition: {why['deciding_condition']}\n"
            f"  - Missing / Limitation: {c['missing_info']} — {why['limitation']}\n"
            f"  - Variety Guidance: {why['variety_guidance']}\n"
            f"  - Sources: {'; '.join(win_lines) if win_lines else 'None'}"
        )

    if plan.get("next_question"):
        lines.extend(["", f"### Practical Next Question\n- {plan['next_question']}"])

    return "\n".join(lines)
