"""
Planting Confirmation, Field Handoff & Post-Sowing Temporal Context
-------------------------------------------------------------------
Supports Milestone 8:
  1. Explicit farmer planting confirmations tied to validated geometry & field_id.
  2. Receiving-side handoff revalidation into monitoring without cross-field leakage.
  3. Temporal elapsed-days calculation using actual acquisition date vs actual sowing date.
  4. Structured monitoring answers separating farmer reports, satellite observations,
     biological growth stage caveats, and imagery provenance.
"""
from datetime import date, datetime
import os
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from utils.crops import CROP_DISPLAY_NAMES
from utils.geo import (
    MIN_FIELD_AREA_HA,
    canonical_field_id,
    format_area_ha,
    validate_field_geometry,
)

PLANTING_CROP_OPTIONS = (
    "Rabi Jowar (Sorghum)",
    "Chickpea (Gram)",
    "Wheat",
    "Other crop",
)

SESSION_LIFETIME_NOTICE = (
    "Planting records and field handoff context are stored in this browser session only "
    "(st.session_state, keyed by field_id) and clear when reloading the page or clearing the field selection."
)

_CROP_KEY_MAP = {
    "rabi jowar (sorghum)": "rabi_jowar",
    "rabi jowar": "rabi_jowar",
    "jowar": "rabi_jowar",
    "chickpea (gram)": "chickpea",
    "chickpea": "chickpea",
    "wheat": "wheat",
}


def _parse_iso_date(val: Any) -> Optional[date]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    text = str(val).strip()
    if not text or text.lower() in ("none", "n/a", "unknown", "unavailable"):
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def get_app_current_date(explicit_date: Optional[date] = None) -> date:
    """Return the app's active local date or an explicit test clock override."""
    if isinstance(explicit_date, datetime):
        return explicit_date.date()
    if isinstance(explicit_date, date):
        return explicit_date
    env_override = os.getenv("AGRISENSE_TEST_CURRENT_DATE", "").strip()
    if env_override:
        parsed = _parse_iso_date(env_override)
        if parsed is not None:
            return parsed
    return date.today()


def validate_saved_planting_consistency(
    planting_record: Optional[Dict[str, Any]],
    *,
    current_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Check whether a saved planting record's sowing date conflicts with current date."""
    eff_today = get_app_current_date(current_date)
    if not isinstance(planting_record, dict):
        return {
            "is_consistent": True,
            "issue_code": None,
            "current_date": eff_today.isoformat(),
            "actual_sowing_date": None,
            "warning_message": None,
        }
    raw_sow = planting_record.get("actual_sowing_date")
    sow_d = _parse_iso_date(raw_sow)
    if sow_d is None:
        return {
            "is_consistent": False,
            "issue_code": "invalid_sowing_date",
            "current_date": eff_today.isoformat(),
            "actual_sowing_date": str(raw_sow or ""),
            "warning_message": (
                f"Saved planting record has an invalid actual sowing date ('{raw_sow}'). "
                "Update the date below or recreate the planting record."
            ),
        }
    if sow_d > eff_today:
        return {
            "is_consistent": False,
            "issue_code": "future_actual_sowing_date",
            "current_date": eff_today.isoformat(),
            "actual_sowing_date": sow_d.isoformat(),
            "warning_message": (
                f"Inconsistent saved record: actual sowing date ({sow_d.isoformat()}) is in the future "
                f"relative to current date ({eff_today.isoformat()}). Future sowing dates belong in 'Plan a crop'; "
                "correct the actual sowing date or remove this test record."
            ),
        }
    return {
        "is_consistent": True,
        "issue_code": None,
        "current_date": eff_today.isoformat(),
        "actual_sowing_date": sow_d.isoformat(),
        "warning_message": None,
    }


def build_planting_record(
    plan: Dict[str, Any],
    polygon_geojson: Optional[dict],
    *,
    actual_crop: str,
    actual_sowing_date: Any,
    actual_variety: Optional[str] = None,
    current_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Create a validated farmer-reported planting record from an approved pre-sowing plan."""
    if not isinstance(plan, dict) or not plan.get("geometry_validation_passed") or not plan.get("in_pilot"):
        raise ValueError("Planting confirmation requires a valid Pune pilot pre-sowing plan.")
    if not polygon_geojson:
        raise ValueError("No field geometry provided for planting confirmation.")

    val = validate_field_geometry(
        polygon_geojson,
        min_area_ha=MIN_FIELD_AREA_HA,
        max_area_ha=2500.0,
        warn_max_area_ha=500.0,
        restrict_to_maharashtra=False,
    )
    if not val["validation_passed"]:
        raise ValueError(" ".join(val["validation_errors"]) or "Invalid field geometry.")

    fid = canonical_field_id(polygon_geojson)
    if fid != plan.get("field_id"):
        raise ValueError(
            f"Field geometry mismatch ({fid} vs plan {plan.get('field_id')}); "
            "re-evaluate the current polygon before recording planting."
        )

    clean_crop = (actual_crop or "").strip()
    if not clean_crop or clean_crop.lower() in ("unknown", "none", "other crop", "select..."):
        raise ValueError("Please specify the actual crop that was planted.")

    sow_d = _parse_iso_date(actual_sowing_date)
    if sow_d is None:
        raise ValueError("Please provide a valid actual sowing date (YYYY-MM-DD).")

    eff_today = get_app_current_date(current_date)
    if sow_d > eff_today:
        raise ValueError(
            f"Actual sowing date ({sow_d.isoformat()}) cannot be in the future (current date: {eff_today.isoformat()}). "
            "Future dates belong in the 'Plan a crop' planning workflow before sowing."
        )

    clean_var = (actual_variety or "").strip()
    if not clean_var or clean_var.lower() in ("none", "not specified"):
        norm_var: Optional[str] = None
    else:
        norm_var = clean_var

    crop_key = _CROP_KEY_MAP.get(clean_crop.lower(), clean_crop.lower().replace(" ", "_"))
    if plan.get("target_season") == "kharif":
        season_keys = {c["crop"].casefold(): c["crop_key"] for c in plan.get("candidates", [])}
        crop_key = season_keys.get(clean_crop.casefold(), clean_crop.lower().replace(" ", "_"))
    return {
        "record_type": "farmer_confirmed_planting",
        "source_label": "Farmer-reported",
        "field_id": fid,
        "polygon_geojson": polygon_geojson,
        "district": plan.get("district"),
        "area_m2": val["area_m2"],
        "area_ha": val["area_ha"],
        "area_hectares": val["area_ha"],
        "area_km2": val["area_km2"],
        "bbox_width_m": val["bbox_width_m"],
        "bbox_height_m": val["bbox_height_m"],
        "centroid_lat": val["centroid_lat"],
        "centroid_lon": val["centroid_lon"],
        "actual_crop": clean_crop,
        "actual_crop_key": crop_key,
        "actual_variety": norm_var,
        "actual_sowing_date": sow_d.isoformat(),
        "planned_context": {
            "planned_sowing_date": plan.get("sowing_date"),
            "planned_target_season": plan.get("target_season"),
            "planned_irrigation": plan.get("irrigation"),
            "planned_varieties": dict(plan.get("varieties") or {}),
        },
        "persistence": "session_state",
        "confirmed_at": datetime.now().isoformat(timespec="seconds"),
    }


def build_handoff_payload(
    plan: Optional[Dict[str, Any]],
    polygon_geojson: dict,
    planting_record: Dict[str, Any],
) -> Dict[str, Any]:
    """Package a confirmed or saved parcel and planting record for the monitoring workflow."""
    fid = canonical_field_id(polygon_geojson)
    if fid != planting_record.get("field_id"):
        raise ValueError("Cannot open monitoring: field geometry does not match planting confirmation.")
    if isinstance(plan, dict) and plan.get("field_id") and fid != plan.get("field_id"):
        raise ValueError("Cannot open monitoring: field geometry does not match current pre-sowing plan.")

    field_name = planting_record.get("field_name")
    default_label = (
        field_name
        or (plan.get("readable_field_label") if isinstance(plan, dict) else None)
        or (plan.get("field_label") if isinstance(plan, dict) else None)
        or f"{planting_record.get('actual_crop', 'Field')} ({fid})"
    )
    return {
        "field_id": fid,
        "planting_id": planting_record.get("planting_id"),
        "field_name": field_name,
        "field_label": default_label,
        "base_label": (plan.get("field_label") if isinstance(plan, dict) else None) or field_name or "Area 1",
        "polygon_geojson": polygon_geojson,
        "district": (plan.get("district") if isinstance(plan, dict) else None) or planting_record.get("district"),
        "area_m2": planting_record.get("area_m2"),
        "area_ha": planting_record.get("area_ha"),
        "area_hectares": planting_record.get("area_ha"),
        "area_km2": planting_record.get("area_km2"),
        "bbox_width_m": planting_record.get("bbox_width_m"),
        "bbox_height_m": planting_record.get("bbox_height_m"),
        "centroid_lat": planting_record.get("centroid_lat"),
        "centroid_lon": planting_record.get("centroid_lon"),
        "planting_record": planting_record,
        "persistence": planting_record.get("persistence", "session_state"),
        "storage_scope": planting_record.get("storage_scope", "session_only"),
        "handed_off_at": datetime.now().isoformat(timespec="seconds"),
    }


def validate_monitoring_handoff(
    handoff: Optional[Dict[str, Any]],
    expected_field_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Revalidate handed-off parcel geometry and planting record at monitoring entry."""
    if not isinstance(handoff, dict) or not handoff.get("polygon_geojson"):
        return False, "Handed-off field is missing parcel geometry.", None

    poly = handoff["polygon_geojson"]
    val = validate_field_geometry(
        poly,
        min_area_ha=MIN_FIELD_AREA_HA,
        max_area_ha=2500.0,
        warn_max_area_ha=500.0,
        restrict_to_maharashtra=False,
    )
    if not val["validation_passed"]:
        return (
            False,
            f"Handed-off field geometry failed revalidation: {' '.join(val['validation_errors'])}",
            None,
        )

    fid = canonical_field_id(poly)
    if handoff.get("field_id") and handoff["field_id"] != fid:
        return (
            False,
            f"Handed-off field ID ({handoff.get('field_id')}) does not match current geometry ({fid}).",
            None,
        )
    if expected_field_id and fid != expected_field_id:
        return (
            False,
            f"Active selection changed to {expected_field_id}; stale handoff for {fid} rejected.",
            None,
        )

    prec = handoff.get("planting_record")
    if not isinstance(prec, dict):
        return False, f"Planting record is missing for field {fid}. Confirm planting first.", None
    if prec.get("field_id") != fid:
        return (
            False,
            f"Planting record belongs to {prec.get('field_id')}, not active field {fid}.",
            None,
        )
    if not (prec.get("actual_crop") or "").strip():
        return False, f"Planting record for field {fid} is incomplete: actual crop is missing.", None
    sow_d = _parse_iso_date(prec.get("actual_sowing_date"))
    if sow_d is None:
        return (
            False,
            f"Planting record for field {fid} is incomplete: actual sowing date is missing or invalid.",
            None,
        )

    var_txt = f" ({prec['actual_variety']})" if prec.get("actual_variety") else ""
    msg = (
        f"Verified handed-off field {fid} ({format_area_ha(val['area_ha'])}) — "
        f"Farmer-reported: {prec['actual_crop']}{var_txt}, actual sowing date {sow_d.isoformat()}."
    )
    return True, msg, {
        **handoff,
        "field_id": fid,
        "area_m2": val["area_m2"],
        "area_ha": val["area_ha"],
        "area_hectares": val["area_ha"],
        "area_km2": val["area_km2"],
        "bbox_width_m": val["bbox_width_m"],
        "bbox_height_m": val["bbox_height_m"],
        "centroid_lat": val["centroid_lat"],
        "centroid_lon": val["centroid_lon"],
    }


def _classify_elapsed_days(days_since_sowing: int, sow_iso: str, quality_ok: bool) -> Dict[str, Any]:
    if days_since_sowing < 0:
        return {
            "temporal_phase": "pre_sowing_history",
            "temporal_label": (
                f"Pre-sowing historical observation ({abs(days_since_sowing)} days before "
                f"farmer-reported sowing on {sow_iso})"
            ),
            "supports_canopy_observation": False,
        }
    if days_since_sowing == 0:
        return {
            "temporal_phase": "sowing_date_baseline",
            "temporal_label": (
                f"On farmer-reported sowing date (0 days since sowing on {sow_iso})"
            ),
            "supports_canopy_observation": False,
        }
    if quality_ok:
        return {
            "temporal_phase": "post_sowing_canopy_window",
            "temporal_label": (
                f"Post-sowing observation ({days_since_sowing} days since "
                f"farmer-reported sowing on {sow_iso})"
            ),
            "supports_canopy_observation": True,
        }
    return {
        "temporal_phase": "insufficient_clear_imagery",
        "temporal_label": (
            f"Cloudy / unusable scene ({days_since_sowing} days after "
            f"farmer-reported sowing on {sow_iso})"
        ),
        "supports_canopy_observation": False,
    }


def extract_run_observation_dates(state: Dict[str, Any]) -> Dict[str, Any]:
    """Derive primary scene and latest eligible real acquisition dates from stored evidence."""
    prov = state.get("provenance") or {}
    imagery_status = state.get("imagery_status")
    exec_mode = str(prov.get("execution_mode") or "mock")
    is_synth = bool(prov.get("is_synthetic_imagery", True))

    primary_scene_id = prov.get("scene_id")
    primary_acq_d = (
        None
        if imagery_status == "insufficient_clear_imagery"
        else _parse_iso_date(prov.get("acquisition_date"))
    )
    primary_iso = primary_acq_d.isoformat() if primary_acq_d else None

    qm = state.get("quality_metrics") or prov.get("quality_metrics") or {}
    # Synthetic and live-fallback runs must never populate "latest real observation" dates.
    latest_real_d: Optional[date] = None
    latest_real_scene_id: Optional[str] = None
    latest_real_passed_qc: bool = False
    latest_real_quality_note: str = "Unavailable (synthetic demonstration / no real satellite observation)"
    if (not is_synth) and (exec_mode not in ("mock", "live_fallback_to_mock")):
        # Tuples: (date, scene_id, passed_quality_checks, quality_note)
        real_candidates: List[Tuple[date, Optional[str], bool, str]] = []
        if primary_acq_d is not None and imagery_status in (None, "accepted", "accepted_quality_unknown"):
            cloud_mask_unavail = qm.get("cloud_masking_status") == "unavailable"
            p_passed = (imagery_status == "accepted") and (not cloud_mask_unavail)
            if p_passed:
                p_note = "Passed AOI clear-pixel quality check."
            elif imagery_status == "accepted_quality_unknown":
                p_note = "Quality checks unverified (field-level usable pixel metadata missing)."
            elif cloud_mask_unavail:
                p_note = "Quality checks unverified (SCL cloud/clear mask unavailable)."
            else:
                p_note = "Quality status not reported."
            real_candidates.append((primary_acq_d, primary_scene_id, p_passed, p_note))

        for obs in (state.get("seasonal_series") or []):
            if not isinstance(obs, dict) or obs.get("is_synthetic", False):
                continue
            obs_d = _parse_iso_date(obs.get("date"))
            if obs_d is None:
                continue
            try:
                u_pct = float(obs.get("usable_pixel_pct", 0.0))
            except (TypeError, ValueError):
                u_pct = 0.0
            ndvi_val = obs.get("mean_ndvi")
            ndvi_ok = ndvi_val is not None and not isinstance(ndvi_val, bool) and np.isfinite(float(ndvi_val))
            explicit_unknown = bool(obs.get("quality_unknown")) or (obs.get("scl_available") is False)
            if u_pct >= 20.0 and ndvi_ok:
                obs_passed = not explicit_unknown
                obs_note = (
                    f"Passed AOI clear-pixel check ({u_pct:.1f}% usable parcel pixels)."
                    if obs_passed
                    else f"Quality check unverified ({u_pct:.1f}% finite pixels; SCL cloud mask unavailable)."
                )
                real_candidates.append((obs_d, obs.get("scene_id"), obs_passed, obs_note))

        if real_candidates:
            latest_real_d, latest_real_scene_id, latest_real_passed_qc, latest_real_quality_note = max(
                real_candidates,
                key=lambda item: (item[0], 1 if item[2] else 0, item[1] or ""),
            )
    elif imagery_status == "insufficient_clear_imagery":
        latest_real_quality_note = "Insufficient clear pixels inside the selected parcel."

    latest_real_iso = latest_real_d.isoformat() if latest_real_d else None
    primary_older = bool(primary_acq_d and latest_real_d and latest_real_d > primary_acq_d)
    return {
        "primary_acquisition_date": primary_iso,
        "primary_scene_id": primary_scene_id,
        "latest_real_observed_acquisition_date": latest_real_iso,
        "latest_real_observed_scene_id": latest_real_scene_id,
        "latest_real_passed_quality_checks": latest_real_passed_qc,
        "latest_real_quality_note": latest_real_quality_note,
        "primary_is_older_than_latest_seasonal": primary_older,
        "is_synthetic_imagery": is_synth,
        "execution_mode": exec_mode,
    }


def compute_temporal_planting_context(
    planting_record: Optional[Dict[str, Any]],
    acquisition_date_raw: Any,
    *,
    imagery_status: Optional[str] = None,
    seasonal_series: Optional[List[Dict[str, Any]]] = None,
    provenance: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Compute elapsed days using actual scene acquisition dates vs actual sowing date."""
    if not isinstance(planting_record, dict):
        return None
    sow_d = _parse_iso_date(planting_record.get("actual_sowing_date"))
    if sow_d is None:
        return None

    sow_iso = sow_d.isoformat()
    planned_iso = (planting_record.get("planned_context") or {}).get("planned_sowing_date")
    quality_ok = imagery_status in (None, "accepted", "accepted_quality_unknown")

    prov_for_dates = dict(provenance or {})
    if acquisition_date_raw is not None and not prov_for_dates.get("acquisition_date"):
        prov_for_dates["acquisition_date"] = acquisition_date_raw
    obs_dates = extract_run_observation_dates({
        "provenance": prov_for_dates,
        "imagery_status": imagery_status,
        "seasonal_series": seasonal_series,
    })

    acq_d = _parse_iso_date(obs_dates["primary_acquisition_date"])
    if acq_d is None:
        phase = "insufficient_clear_imagery" if imagery_status == "insufficient_clear_imagery" else "no_acquisition"
        ctx = {
            "actual_sowing_date": sow_iso,
            "planned_sowing_date": planned_iso,
            "acquisition_date": None,
            "primary_acquisition_date": None,
            "primary_scene_id": obs_dates["primary_scene_id"],
            "days_since_sowing": None,
            "primary_days_since_sowing": None,
            "temporal_phase": phase,
            "temporal_label": "No usable satellite acquisition date; farmer-reported planting record retained.",
            "supports_canopy_observation": False,
            "elapsed_days_note": "Days since sowing could not be calculated without a usable acquisition date.",
            "seasonal_observations_elapsed": [],
        }
    else:
        days = (acq_d - sow_d).days
        cls = _classify_elapsed_days(days, sow_iso, quality_ok)
        ctx = {
            "actual_sowing_date": sow_iso,
            "planned_sowing_date": planned_iso,
            "acquisition_date": acq_d.isoformat(),
            "primary_acquisition_date": acq_d.isoformat(),
            "primary_scene_id": obs_dates["primary_scene_id"],
            "days_since_sowing": days,
            "primary_days_since_sowing": days,
            "temporal_phase": cls["temporal_phase"],
            "temporal_label": cls["temporal_label"],
            "supports_canopy_observation": cls["supports_canopy_observation"],
            "elapsed_days_note": (
                f"{days} days since farmer-reported actual sowing ({sow_iso} -> {acq_d.isoformat()}). "
                "Elapsed days alone do not establish a biological growth stage."
            ),
            "seasonal_observations_elapsed": [],
        }

    latest_real_d = _parse_iso_date(obs_dates["latest_real_observed_acquisition_date"])
    ctx["latest_real_observed_acquisition_date"] = obs_dates["latest_real_observed_acquisition_date"]
    ctx["latest_real_observed_scene_id"] = obs_dates["latest_real_observed_scene_id"]
    ctx["latest_real_days_since_sowing"] = (latest_real_d - sow_d).days if latest_real_d else None
    ctx["latest_real_passed_quality_checks"] = obs_dates["latest_real_passed_quality_checks"]
    ctx["latest_real_quality_note"] = obs_dates["latest_real_quality_note"]
    ctx["primary_is_older_than_latest_seasonal"] = obs_dates["primary_is_older_than_latest_seasonal"]

    elapsed_list = []
    for obs in (seasonal_series or []):
        obs_d = _parse_iso_date(obs.get("date"))
        if obs_d is None:
            continue
        obs_days = (obs_d - sow_d).days
        obs_u = float(obs.get("usable_pixel_pct", 0.0))
        obs_cls = _classify_elapsed_days(obs_days, sow_iso, obs_u > 0.0)
        elapsed_list.append({
            "date": obs_d.isoformat(),
            "scene_id": obs.get("scene_id"),
            "days_since_sowing": obs_days,
            "temporal_phase": obs_cls["temporal_phase"],
            "temporal_label": obs_cls["temporal_label"],
            "usable_pixel_pct": obs_u,
            "mean_ndvi": obs.get("mean_ndvi"),
        })
    ctx["seasonal_observations_elapsed"] = elapsed_list
    return ctx


def _extract_spectral_means(state: Dict[str, Any]) -> Dict[str, Optional[float]]:
    out: Dict[str, Optional[float]] = {}
    for key in ("ndvi", "ndmi", "ndre"):
        arr = state.get(key)
        if arr is not None:
            vals = np.asarray(arr, dtype=float)
            finite = vals[np.isfinite(vals)]
            out[key] = round(float(np.mean(finite)), 3) if len(finite) > 0 else None
        else:
            out[key] = None
    return out


def build_monitoring_summary(state: Dict[str, Any]) -> Dict[str, Any]:
    """Answer the three core monitoring questions clearly and keep evidence layers separate."""
    prov = state.get("provenance") or {}
    aoi = prov.get("aoi") or {}
    field_id = state.get("field_id") or aoi.get("field_id")
    if not field_id and state.get("polygon_geojson"):
        field_id = canonical_field_id(state["polygon_geojson"])

    planting = state.get("planting_record")
    imagery_status = state.get("imagery_status")
    acq_raw = prov.get("acquisition_date")
    run_dates = extract_run_observation_dates(state)
    t_ctx = state.get("temporal_context") or compute_temporal_planting_context(
        planting,
        acq_raw,
        imagery_status=imagery_status,
        seasonal_series=state.get("seasonal_series"),
        provenance=prov,
    )

    # 1. What did the farmer report planting?
    if isinstance(planting, dict):
        crop_str = planting.get("actual_crop") or "Unspecified"
        var_str = planting.get("actual_variety") or "Not specified"
        sow_str = planting.get("actual_sowing_date") or "Unknown"
        planned_sow = (planting.get("planned_context") or {}).get("planned_sowing_date")
        planned_note = f" (Planned sowing date kept separate: {planned_sow})" if planned_sow and planned_sow != sow_str else ""
        storage_note = (
            "Saved in local private pilot workspace."
            if planting.get("storage_scope") in ("saved_workspace", "private_local_workspace")
            else "Stored in browser session state (keyed by field_id)."
        )
        name_note = f" | Field Name: {planting['field_name']}" if planting.get("field_name") else ""
        q1_answer = (
            f"Farmer-reported crop: {crop_str} (Variety: {var_str}). "
            f"Farmer-reported actual sowing date: {sow_str}{planned_note}{name_note}. "
            f"{storage_note}"
        )
    else:
        crop_str = None
        var_str = None
        sow_str = None
        q1_answer = "No farmer-reported planting record attached for this field (standalone satellite monitoring run)."

    # 2. What did the satellite observe, on which acquisition date, and over how much of the field?
    exec_mode = prov.get("execution_mode", "mock")
    is_synth = bool(prov.get("is_synthetic_imagery", True))
    scene_id = prov.get("scene_id") or "Unavailable"
    acq_short = run_dates["primary_acquisition_date"]
    latest_real_iso = run_dates["latest_real_observed_acquisition_date"]
    latest_real_scene = run_dates["latest_real_observed_scene_id"]
    primary_older = run_dates["primary_is_older_than_latest_seasonal"]

    if is_synth or exec_mode in ("mock", "live_fallback_to_mock"):
        latest_real_note = "Unavailable (synthetic / fallback demonstration run — no real satellite observation retrieved)"
    elif latest_real_iso and primary_older:
        latest_real_note = (
            f"{latest_real_iso} (Scene: {latest_real_scene}; newer seasonal observation than primary scene {acq_short})"
        )
    elif latest_real_iso:
        latest_real_note = f"{latest_real_iso} (Scene: {latest_real_scene}; matches primary assessment scene)"
    else:
        latest_real_note = "Unavailable (no qualifying cloud-free real acquisition in this run)"

    qm = state.get("quality_metrics") or prov.get("quality_metrics") or {}
    aoi_px = qm.get("aoi_pixels")
    usable_px = qm.get("crop_usable_pixels") or qm.get("usable_pixels")
    usable_pct = qm.get("crop_usable_pixel_pct", state.get("valid_pixels_pct"))
    area_ha = aoi.get("area_ha", aoi.get("area_hectares"))
    area_disp = format_area_ha(area_ha) if area_ha is not None else "Unknown area"

    means = _extract_spectral_means(state)
    ndvi_txt = f"{means['ndvi']:.3f}" if means["ndvi"] is not None else "Unavailable"
    ndmi_txt = f"{means['ndmi']:.3f}" if means["ndmi"] is not None else "Unavailable"
    ndre_txt = f"{means['ndre']:.3f}" if means["ndre"] is not None else "Unavailable"

    if exec_mode == "live" and not is_synth:
        prov_label = f"Genuine Satellite Observation ({prov.get('provider', 'Sentinel-2 L2A')})"
    elif exec_mode == "labelled_fixture" and not is_synth:
        prov_label = f"Labelled Satellite Observation Fixture ({prov.get('provider', 'Sentinel-2 L2A')})"
    elif exec_mode == "live_fallback_to_mock":
        prov_label = "Synthetic Fallback Raster (Live retrieval failed — NOT live telemetry)"
    else:
        prov_label = "Synthetic Demonstration Raster (Mock Mode — NOT live satellite observation)"

    pheno_prov = state.get("phenology_provenance") or {}
    crop_status = state.get("crop_decision_status")
    sat_crop = state.get("crop_type") or "uncertain"
    sat_crop_name = CROP_DISPLAY_NAMES.get(sat_crop, sat_crop)
    if imagery_status == "insufficient_clear_imagery" or crop_status == "unavailable":
        sat_classifier_label = "Unavailable (insufficient clear imagery)"
        cov_txt = (
            f"{usable_pct:.1f}% usable ({usable_px:,}/{aoi_px:,} pixels)"
            if usable_pct is not None and usable_px is not None and aoi_px
            else "Insufficient clear pixels inside AOI"
        )
        q2_answer = (
            f"Imagery provenance: {prov_label}. Primary scene: {scene_id} (Acquisition: Unavailable/Rejected; "
            f"candidate date: {acq_raw or 'N/A'}). Latest real observation: {latest_real_note}. "
            f"Usable field coverage: {cov_txt} over {area_disp}. "
            f"Spectral indices unavailable; satellite species ranking: {sat_classifier_label}."
        )
    else:
        if crop_status == "no_crop":
            sat_classifier_label = f"{sat_crop_name} (non-agricultural land cover heuristic)"
        elif pheno_prov.get("crop_ranking_withheld") or sat_crop == "uncertain":
            sat_classifier_label = "Satellite species ranking withheld (insufficient seasonal stage evidence; no species score assigned)"
        else:
            conf = state.get("crop_confidence")
            conf_s = f"{conf:.0%}" if conf is not None else "N/A"
            sat_classifier_label = f"Heuristic satellite match: {sat_crop_name} ({conf_s} uncalibrated score)"

        cov_txt = (
            f"{usable_pct:.1f}% of parcel ({usable_px:,}/{aoi_px:,} AOI pixels)"
            if usable_pct is not None and usable_px is not None and aoi_px
            else f"{usable_pct:.1f}% of parcel" if usable_pct is not None else "Unknown coverage"
        )
        q2_answer = (
            f"Imagery provenance: {prov_label}. Primary scene: {scene_id} acquired on {acq_short or 'Unknown date'}. "
            f"Latest real observation: {latest_real_note}. "
            f"Field coverage: {cov_txt} across {area_disp}. Mean NDVI={ndvi_txt}, NDMI={ndmi_txt}, NDRE={ndre_txt}. "
            f"Satellite classifier status: {sat_classifier_label}."
        )

    # 3. What can AgriSense reasonably conclude from those observations?
    safeguard = (
        "Farmer-reported crop species does not assign or modify satellite classifier scores, and "
        "elapsed days since sowing alone do not establish a biological growth stage without physical field inspection."
    )
    if imagery_status == "insufficient_clear_imagery" or crop_status == "unavailable":
        q3_answer = (
            "Satellite observation quality did not pass the usable-pixel threshold (cloudy, shadowed, or off-swath), "
            "so no current canopy conclusion can be drawn from satellite reflectance. "
            + ("The farmer-reported planting record is retained unchanged. " if planting else "")
            + safeguard
        )
    elif t_ctx and t_ctx["temporal_phase"] == "pre_sowing_history":
        q3_answer = (
            f"This acquisition ({t_ctx['acquisition_date']}) occurred {abs(t_ctx['days_since_sowing'])} days BEFORE "
            f"the farmer-reported actual sowing date ({t_ctx['actual_sowing_date']}). It belongs strictly to pre-sowing "
            "field surface history (soil, stubble, or prior vegetation) and cannot evaluate crop establishment or "
            "standing vigor for the newly planted crop. " + safeguard
        )
    elif t_ctx and t_ctx["temporal_phase"] == "sowing_date_baseline":
        q3_answer = (
            f"This acquisition ({t_ctx['acquisition_date']}) falls ON the farmer-reported actual sowing date "
            f"(0 days since sowing on {t_ctx['actual_sowing_date']}). It serves only as a sowing-day surface baseline "
            "and does not show post-emergence crop growth. " + safeguard
        )
    elif t_ctx and t_ctx["temporal_phase"] == "post_sowing_canopy_window":
        synth_note = (
            "Because this run uses a synthetic demonstration raster rather than live satellite telemetry, spectral values "
            "demonstrate pipeline logic rather than real field conditions. "
            if is_synth
            else ""
        )
        q3_answer = (
            f"At +{t_ctx['days_since_sowing']} days after farmer-reported sowing ({t_ctx['actual_sowing_date']} to "
            f"{t_ctx['acquisition_date']}), valid parcel pixels support a surface/canopy spectral observation "
            f"(mean NDVI={ndvi_txt}, NDMI={ndmi_txt}; diagnosis pattern: {state.get('diagnosis', 'N/A')}). "
            + synth_note
            + safeguard
        )
    else:
        synth_note = (
            "Imagery comes from a synthetic demonstration raster, so spectral values do not represent live parcel conditions. "
            if is_synth
            else ""
        )
        q3_answer = (
            f"Surface spectral summary completed (diagnosis pattern: {state.get('diagnosis', 'N/A')}; "
            f"mean NDVI={ndvi_txt}, NDMI={ndmi_txt}). " + synth_note + safeguard
        )

    return {
        "field_id": field_id,
        "planting_id": planting.get("planting_id") if isinstance(planting, dict) else None,
        "field_name": planting.get("field_name") if isinstance(planting, dict) else None,
        "has_planting_record": isinstance(planting, dict),
        "farmer_reported_crop": crop_str,
        "farmer_reported_variety": var_str,
        "farmer_reported_sowing_date": sow_str,
        "planned_sowing_date": (planting.get("planned_context") or {}).get("planned_sowing_date") if isinstance(planting, dict) else None,
        "acquisition_date": acq_short,
        "primary_acquisition_date": acq_short,
        "primary_scene_id": scene_id,
        "primary_days_since_sowing": t_ctx["days_since_sowing"] if t_ctx else None,
        "latest_real_observed_acquisition_date": latest_real_iso,
        "latest_real_observed_scene_id": latest_real_scene,
        "latest_real_days_since_sowing": t_ctx.get("latest_real_days_since_sowing") if t_ctx else None,
        "latest_real_passed_quality_checks": run_dates["latest_real_passed_quality_checks"],
        "latest_real_quality_note": run_dates["latest_real_quality_note"],
        "latest_real_observation_note": latest_real_note,
        "primary_is_older_than_latest_seasonal": primary_older,
        "days_since_sowing": t_ctx["days_since_sowing"] if t_ctx else None,
        "temporal_phase": t_ctx["temporal_phase"] if t_ctx else None,
        "temporal_label": t_ctx["temporal_label"] if t_ctx else None,
        "imagery_provenance": prov_label,
        "execution_mode": exec_mode,
        "is_synthetic_imagery": is_synth,
        "satellite_classifier_status": sat_classifier_label,
        "usable_pixel_pct": usable_pct,
        "usable_pixels": usable_px,
        "aoi_pixels": aoi_px,
        "area_ha": area_ha,
        "mean_ndvi": means["ndvi"],
        "mean_ndmi": means["ndmi"],
        "mean_ndre": means["ndre"],
        "q1_farmer_reported": q1_answer,
        "q2_satellite_observed": q2_answer,
        "q3_conclusion": q3_answer,
        "biological_stage_disclaimer": safeguard,
    }
