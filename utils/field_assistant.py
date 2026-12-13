"""
Bounded Field Assistant Service ("Ask about this field")
-------------------------------------------------------
Provides three strict read-only tools backed by existing AgriSense planner,
planting, and monitoring evidence:
  1. compare_planning_scenarios — preview changing irrigation without mutating plan/planting/assessment.
  2. inspect_assessment         — report exact primary scene date, scene ID, NDVI, coverage, provider,
                                  and explain newer seasonal observations without substituting metrics.
  3. explain_crop_decision      — explain insufficient or conflicting crop rules and ask at most one
                                  follow-up question when the answer can change the decision.

Supports:
  - Offline clickable quick actions (deterministic Python, zero model dependency).
  - Free-text routing & grounded phrasing via configured Gemini model or reproducible test fixtures,
    with strict argument validation and safe degradation on model failure or invalid tool requests.
"""
from datetime import date
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

import utils.config as config
from utils.crop_planner import PILOT_CROPS, evaluate_maharashtra_rabi_plan, evaluate_pune_rabi_plan
from utils.planting import build_monitoring_summary, extract_run_observation_dates

ALLOWED_TOOLS = (
    "compare_planning_scenarios",
    "inspect_assessment",
    "explain_crop_decision",
)

OFFLINE_QUICK_QUESTIONS: Tuple[Tuple[str, str, str, Dict[str, Any]], ...] = (
    (
        "what_if_lose_irrigation",
        "What changes if I lose irrigation?",
        "compare_planning_scenarios",
        {"target_irrigation": "rainfed"},
    ),
    (
        "which_image_ndvi",
        "Which image gave me this NDVI?",
        "inspect_assessment",
        {"include_newer_ndvi": False},
    ),
    (
        "why_chickpea_insufficient",
        "Why is chickpea guidance insufficient?",
        "explain_crop_decision",
        {"crop_key": "chickpea"},
    ),
)

_CROP_ALIASES = {
    "rabi_jowar": "rabi_jowar",
    "rabi jowar": "rabi_jowar",
    "rabi jowar (sorghum)": "rabi_jowar",
    "jowar": "rabi_jowar",
    "sorghum": "rabi_jowar",
    "chickpea": "chickpea",
    "chickpea (gram)": "chickpea",
    "gram": "chickpea",
    "chana": "chickpea",
    "wheat": "wheat",
}

_IRRIGATION_ALIASES = {
    "rainfed": "rainfed",
    "assured_irrigation": "assured_irrigation",
    "assured irrigation": "assured_irrigation",
    "assured": "assured_irrigation",
    "irrigated": "assured_irrigation",
    "unknown": "unknown",
}


def validate_tool_request(
    tool_name: Any,
    args: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Validate LLM-proposed or user-dispatched tool name and bounded schema arguments."""
    if not isinstance(tool_name, str) or tool_name not in ALLOWED_TOOLS:
        return False, f"Disallowed or unsupported tool '{tool_name}'.", None

    if args is None:
        args = {}
    if not isinstance(args, dict):
        return False, "Tool arguments must be a JSON object.", None

    if tool_name == "compare_planning_scenarios":
        extra = set(args.keys()) - {"target_irrigation"}
        if extra:
            return False, f"Unexpected argument(s) for compare_planning_scenarios: {sorted(extra)}.", None
        raw_irr = args.get("target_irrigation", "rainfed")
        if not isinstance(raw_irr, str):
            return False, "target_irrigation must be a string.", None
        norm_irr = _IRRIGATION_ALIASES.get(raw_irr.strip().lower())
        if not norm_irr:
            return False, f"Invalid target_irrigation '{raw_irr}'.", None
        return True, "ok", {"target_irrigation": norm_irr}

    if tool_name == "inspect_assessment":
        extra = set(args.keys()) - {"include_newer_ndvi"}
        if extra:
            return False, f"Unexpected argument(s) for inspect_assessment: {sorted(extra)}.", None
        inc = args.get("include_newer_ndvi", False)
        if not isinstance(inc, bool):
            return False, "include_newer_ndvi must be a boolean.", None
        return True, "ok", {"include_newer_ndvi": inc}

    if tool_name == "explain_crop_decision":
        extra = set(args.keys()) - {"crop_key"}
        if extra:
            return False, f"Unexpected argument(s) for explain_crop_decision: {sorted(extra)}.", None
        raw_crop = args.get("crop_key", "chickpea")
        if not isinstance(raw_crop, str):
            return False, "crop_key must be a string.", None
        norm_crop = _CROP_ALIASES.get(raw_crop.strip().lower())
        if not norm_crop or norm_crop not in PILOT_CROPS:
            return False, f"Unsupported crop_key '{raw_crop}'.", None
        return True, "ok", {"crop_key": norm_crop}

    return False, f"Unhandled tool '{tool_name}'.", None


def compare_planning_scenarios(
    active_plan: Optional[Dict[str, Any]],
    *,
    polygon_geojson: Optional[dict] = None,
    target_irrigation: str = "rainfed",
) -> Dict[str, Any]:
    """Preview crop-decision differences for an alternative irrigation regime without side effects."""
    if not isinstance(active_plan, dict):
        return {
            "tool": "compare_planning_scenarios",
            "status": "unavailable",
            "field_id": None,
            "rule_ids": [],
            "scene_ids": [],
            "is_preview": True,
            "summary_text": (
                "No active pre-sowing plan is selected. Select or draw a Pune field under **Plan a crop** "
                "before comparing irrigation scenarios."
            ),
            "comparisons": [],
            "changed_crops": [],
        }

    fid = active_plan.get("field_id")
    if not active_plan.get("geometry_validation_passed", True) or not active_plan.get("in_pilot"):
        return {
            "tool": "compare_planning_scenarios",
            "status": "unavailable",
            "field_id": fid,
            "rule_ids": [],
            "scene_ids": [],
            "is_preview": True,
            "summary_text": active_plan.get(
                "pilot_message",
                "Irrigation scenario comparison is available for valid fields inside the Pune Rabi pilot.",
            ),
            "comparisons": [],
            "changed_crops": [],
        }

    poly = polygon_geojson or active_plan.get("polygon_geojson")
    if not poly:
        return {
            "tool": "compare_planning_scenarios",
            "status": "unavailable",
            "field_id": fid,
            "rule_ids": [],
            "scene_ids": [],
            "is_preview": True,
            "summary_text": "Field boundary geometry is missing for the active plan; re-select the parcel first.",
            "comparisons": [],
            "changed_crops": [],
        }

    ok, err, clean_args = validate_tool_request("compare_planning_scenarios", {"target_irrigation": target_irrigation})
    if not ok or clean_args is None:
        raise ValueError(err)
    norm_target = clean_args["target_irrigation"]

    sow_d = date.fromisoformat(str(active_plan["sowing_date"])[:10])
    dec_d = date.fromisoformat(str(active_plan["decision_date"])[:10])
    baseline_only = bool(active_plan.get("baseline_calendar_only", False))
    varieties = dict(active_plan.get("varieties") or {})
    cur_irrig = str(active_plan.get("irrigation") or "unknown")

    alt_plan = evaluate_maharashtra_rabi_plan(
        polygon_geojson=poly,
        sowing_date=sow_d,
        target_season=str(active_plan.get("target_season") or "rabi"),
        irrigation=norm_target,
        decision_date=dec_d,
        baseline_calendar_only=baseline_only,
        varieties=varieties,
        field_label=active_plan.get("field_label"),
    )

    cur_by_crop = {c["crop_key"]: c for c in (active_plan.get("candidates") or [])}
    alt_by_crop = {c["crop_key"]: c for c in (alt_plan.get("candidates") or [])}

    comparisons: List[Dict[str, Any]] = []
    changed_crops: List[Dict[str, Any]] = []
    rule_ids: List[str] = []

    for ck in alt_by_crop:
        cur_c = cur_by_crop.get(ck)
        alt_c = alt_by_crop.get(ck)
        if not cur_c or not alt_c:
            continue
        cur_rules = [s["rule_id"] for s in (cur_c.get("sources") or []) if s.get("rule_id")]
        alt_rules = [s["rule_id"] for s in (alt_c.get("sources") or []) if s.get("rule_id")]
        pair_rules = list(dict.fromkeys(cur_rules + alt_rules))
        status_changed = cur_c["status"] != alt_c["status"]
        comp = {
            "crop_key": ck,
            "crop": cur_c["crop"],
            "current_status": cur_c["status"],
            "proposed_status": alt_c["status"],
            "status_changed": status_changed,
            "current_condition": cur_c["deciding_condition"],
            "proposed_condition": alt_c["deciding_condition"],
            "current_rule_ids": cur_rules,
            "proposed_rule_ids": alt_rules,
            "rule_ids": pair_rules,
        }
        comparisons.append(comp)
        if status_changed:
            changed_crops.append(comp)
            for rid in pair_rules:
                if rid not in rule_ids:
                    rule_ids.append(rid)

    if not rule_ids:
        for comp in comparisons:
            for rid in comp["rule_ids"]:
                if rid not in rule_ids:
                    rule_ids.append(rid)

    cur_disp = cur_irrig.replace("_", " ").title()
    tgt_disp = norm_target.replace("_", " ").title()
    src_note = "CRIDA Sec 1.12 Baseline Only" if baseline_only else "CRIDA Sec 1.12 + MPKV Varieties"

    if cur_irrig == norm_target:
        summary_text = (
            f"Preview for field `{fid}` ({sow_d.isoformat()}, {src_note}): your current plan already uses "
            f"**{tgt_disp}**, so no crop decision changes. Saved plan, planting confirmation, and assessments remain untouched."
        )
    elif changed_crops:
        lines = [
            f"Preview for field `{fid}` (`{sow_d.isoformat()}`, {src_note}) switching from **{cur_disp}** to **{tgt_disp}** "
            "*(preview only — saved plan, planting, and assessments remain unchanged)*:"
        ]
        for ch in changed_crops:
            r_str = ", ".join(f"`{r}`" for r in ch["rule_ids"]) or "N/A"
            lines.append(
                f"- **{ch['crop']}** changes from **{ch['current_status']}** to **{ch['proposed_status']}** "
                f"(Proposed rule: {ch['proposed_condition']} · Rules: {r_str})"
            )
        unchanged_names = [c["crop"] for c in comparisons if not c["status_changed"]]
        if unchanged_names:
            lines.append(f"- Unchanged status: {', '.join(unchanged_names)}.")
        summary_text = "\n".join(lines)
    else:
        unchanged_bits = [f"{c['crop']} stays **{c['proposed_status']}**" for c in comparisons]
        summary_text = (
            f"Preview for field `{fid}` (`{sow_d.isoformat()}`, {src_note}) switching from **{cur_disp}** to **{tgt_disp}**: "
            f"no evaluated crop status changes ({'; '.join(unchanged_bits)}). "
            "Saved plan, planting confirmation, and assessments remain unchanged."
        )

    return {
        "tool": "compare_planning_scenarios",
        "status": "ok",
        "field_id": fid,
        "sowing_date": sow_d.isoformat(),
        "target_season": active_plan.get("target_season"),
        "baseline_calendar_only": baseline_only,
        "varieties": varieties,
        "current_irrigation": cur_irrig,
        "target_irrigation": norm_target,
        "is_preview": True,
        "comparisons": comparisons,
        "changed_crops": changed_crops,
        "rule_ids": rule_ids,
        "scene_ids": [],
        "summary_text": summary_text,
    }


def _find_seasonal_observation_ndvi(
    seasonal_series: Optional[List[Dict[str, Any]]],
    target_date: Optional[str],
    target_scene_id: Optional[str],
) -> Tuple[Optional[float], Optional[float], bool]:
    """Look up recorded NDVI and usable % for a specific seasonal scene without fallback guessing."""
    if not seasonal_series or (not target_date and not target_scene_id):
        return None, None, False
    match = None
    for obs in seasonal_series:
        if not isinstance(obs, dict):
            continue
        if target_scene_id and obs.get("scene_id") == target_scene_id:
            match = obs
            break
    if match is None and target_date:
        for obs in seasonal_series:
            if isinstance(obs, dict) and str(obs.get("date") or "")[:10] == target_date:
                match = obs
                break
    if match is None:
        return None, None, False
    raw_ndvi = match.get("mean_ndvi")
    ndvi_val = None
    if raw_ndvi is not None and not isinstance(raw_ndvi, bool):
        try:
            f_val = float(raw_ndvi)
            if np.isfinite(f_val):
                ndvi_val = round(f_val, 3)
        except (TypeError, ValueError):
            ndvi_val = None
    raw_usable = match.get("usable_pixel_pct")
    usable_val = None
    if raw_usable is not None and not isinstance(raw_usable, bool):
        try:
            usable_val = round(float(raw_usable), 1)
        except (TypeError, ValueError):
            usable_val = None
    return ndvi_val, usable_val, True


def inspect_assessment(
    active_result: Optional[Dict[str, Any]],
    *,
    saved_assessment: Optional[Dict[str, Any]] = None,
    include_newer_ndvi: bool = False,
) -> Dict[str, Any]:
    """Read primary assessment image metrics & provenance, separating any newer observation cleanly."""
    ok, err, clean_args = validate_tool_request("inspect_assessment", {"include_newer_ndvi": include_newer_ndvi})
    if not ok or clean_args is None:
        raise ValueError(err)
    inc_newer = clean_args["include_newer_ndvi"]

    if isinstance(active_result, dict) and not active_result.get("error"):
        obs_dates = extract_run_observation_dates(active_result)
        summary = active_result.get("monitoring_summary") or build_monitoring_summary(active_result)
        prov = active_result.get("provenance") or {}
        fid = summary.get("field_id") or active_result.get("field_id")
        pid = summary.get("planting_id") or (active_result.get("planting_record") or {}).get("planting_id")
        primary_date = obs_dates["primary_acquisition_date"]
        primary_scene = obs_dates["primary_scene_id"]
        primary_ndvi = summary.get("mean_ndvi")
        if primary_ndvi is None and active_result.get("ndvi") is not None:
            arr = np.asarray(active_result["ndvi"], dtype=float)
            fin = arr[np.isfinite(arr)]
            if len(fin) > 0:
                primary_ndvi = round(float(np.mean(fin)), 3)
        usable_pct = summary.get("usable_pixel_pct")
        if usable_pct is None and active_result.get("valid_pixels_pct") is not None:
            usable_pct = round(float(active_result["valid_pixels_pct"]), 1)
        provider = prov.get("provider") or "Unknown imagery provider"
        exec_mode = obs_dates["execution_mode"]
        is_synth = obs_dates["is_synthetic_imagery"]
        imagery_status = active_result.get("imagery_status")
        latest_date = obs_dates["latest_real_observed_acquisition_date"]
        latest_scene = obs_dates["latest_real_observed_scene_id"]
        latest_passed = obs_dates["latest_real_passed_quality_checks"]
        latest_qnote = obs_dates["latest_real_quality_note"]
        primary_older = obs_dates["primary_is_older_than_latest_seasonal"]

        # Also recognize newer seasonal metadata even when mean_ndvi was not computed/recorded
        if (not is_synth) and (exec_mode not in ("mock", "live_fallback_to_mock")) and not primary_older:
            meta_latest = summary.get("latest_real_observed_acquisition_date")
            if meta_latest and primary_date and str(meta_latest)[:10] > str(primary_date)[:10]:
                latest_date = str(meta_latest)[:10]
                latest_scene = summary.get("latest_real_observed_scene_id") or latest_scene
                latest_passed = bool(summary.get("latest_real_passed_quality_checks", False))
                latest_qnote = summary.get("latest_real_quality_note") or "Mean NDVI unavailable for newer observation."
                primary_older = True
            else:
                for obs in (active_result.get("seasonal_series") or []):
                    if isinstance(obs, dict) and obs.get("date") and primary_date and str(obs["date"])[:10] > str(primary_date)[:10]:
                        latest_date = str(obs["date"])[:10]
                        latest_scene = obs.get("scene_id") or latest_scene
                        latest_passed = bool(obs.get("passed_quality_checks", False))
                        latest_qnote = "Newer observation recorded without finite mean NDVI."
                        primary_older = True
                        break

        newer_ndvi, newer_usable, newer_found = _find_seasonal_observation_ndvi(
            active_result.get("seasonal_series"),
            latest_date,
            latest_scene,
        )
        assessment_source = "active_monitoring_result"
    elif isinstance(saved_assessment, dict):
        fid = saved_assessment.get("field_id")
        pid = saved_assessment.get("planting_id")
        primary_date = saved_assessment.get("primary_acquisition_date")
        primary_scene = saved_assessment.get("primary_scene_id")
        primary_ndvi = saved_assessment.get("mean_ndvi")
        usable_pct = saved_assessment.get("aoi_usable_pct", saved_assessment.get("usable_pixel_pct"))
        provider = saved_assessment.get("provider") or saved_assessment.get("imagery_provider") or "Saved workspace record"
        exec_mode = str(saved_assessment.get("execution_mode") or "mock")
        is_synth = bool(saved_assessment.get("is_synthetic_imagery", True))
        imagery_status = saved_assessment.get("imagery_status")
        latest_date = saved_assessment.get("latest_real_observed_acquisition_date")
        latest_scene = saved_assessment.get("latest_real_observed_scene_id")
        latest_passed = bool(saved_assessment.get("latest_real_passed_quality_checks"))
        latest_qnote = saved_assessment.get("latest_real_quality_note") or "Quality note not recorded."
        primary_older = bool(saved_assessment.get("primary_is_older_than_latest_seasonal"))
        newer_ndvi, newer_usable, newer_found = _find_seasonal_observation_ndvi(
            saved_assessment.get("seasonal_series"),
            latest_date,
            latest_scene,
        )
        assessment_source = "saved_workspace_assessment"
    else:
        return {
            "tool": "inspect_assessment",
            "status": "unavailable",
            "field_id": None,
            "planting_id": None,
            "rule_ids": [],
            "scene_ids": [],
            "summary_text": (
                "No satellite assessment is currently available for this field. Run analysis under **Monitor a field** "
                "(or reopen a planting with a saved assessment) to inspect the image source."
            ),
        }

    scene_ids = [s for s in dict.fromkeys([primary_scene, latest_scene]) if s and s != "Unavailable"]

    if exec_mode == "live" and not is_synth:
        prov_tag = "Live Copernicus Sentinel-2 satellite imagery"
    elif exec_mode == "live_fallback_to_mock":
        prov_tag = "Live fallback -> Synthetic demonstration raster (NOT live satellite data)"
    elif exec_mode == "labelled_fixture" and not is_synth:
        prov_tag = "Labelled Sentinel-2 fixture (offline test scene)"
    else:
        prov_tag = "Synthetic demonstration raster (Mock Mode — NOT real satellite data)"

    ndvi_disp = f"{float(primary_ndvi):.3f}" if primary_ndvi is not None else "Unavailable"
    cov_disp = f"{float(usable_pct):.1f}%" if usable_pct is not None else "Unavailable"

    if imagery_status == "insufficient_clear_imagery":
        lines = [
            f"Assessment image provenance for field `{fid}` ({prov_tag}):",
            f"- Clear imagery was **insufficient** over your field (`{primary_scene or 'N/A'}`, provider: {provider}), so NDVI is **Unavailable**.",
            f"- Usable AOI coverage: **{cov_disp}**.",
        ]
    else:
        lines = [
            f"Assessment NDVI provenance for field `{fid}` ({prov_tag}):",
            f"- **Image used for this assessment:** `{primary_date or 'Unavailable'}` (`{primary_scene or 'N/A'}`)",
            f"- **NDVI from this image:** `{ndvi_disp}` · **Usable AOI coverage:** `{cov_disp}`",
            f"- **Imagery provider:** {provider}",
        ]

    if primary_older and latest_date:
        lbl = "Latest clear observation retrieved" if latest_passed else "Latest real observation retrieved"
        lines.append(
            f"- **{lbl}:** `{latest_date}` (`{latest_scene or 'N/A'}`). "
            f"The displayed NDVI (`{ndvi_disp}`) and map metrics come strictly from the primary image **`{primary_date}`**, "
            f"while `{latest_date}` is a separate newer seasonal observation."
        )
        if not latest_passed:
            lines.append(f"- **Newer observation quality:** {latest_qnote}")
        if inc_newer:
            if newer_ndvi is not None:
                nu_str = f" (usable AOI coverage `{newer_usable:.1f}%`)" if newer_usable is not None else ""
                lines.append(
                    f"- **Separate NDVI recorded on `{latest_date}` (`{latest_scene}`):** `{newer_ndvi:.3f}`{nu_str}."
                )
            else:
                lines.append(
                    f"- **Separate NDVI on `{latest_date}` (`{latest_scene or 'N/A'}`):** Unavailable (no finite mean NDVI was recorded for that observation)."
                )
        else:
            if newer_ndvi is not None:
                lines.append(
                    f"- That newer observation on `{latest_date}` has a separate recorded NDVI available if you ask for it specifically."
                )
            else:
                lines.append(
                    f"- The newer observation on `{latest_date}` does not have a recorded NDVI value (unavailable)."
                )
    elif inc_newer:
        if is_synth or exec_mode in ("mock", "live_fallback_to_mock"):
            lines.append("- No newer real satellite observation is available because this run used synthetic demonstration imagery.")
        else:
            lines.append("- No newer observation beyond the image used for this assessment was recorded in this run.")

    return {
        "tool": "inspect_assessment",
        "status": "ok" if imagery_status != "insufficient_clear_imagery" else "insufficient_clear_imagery",
        "assessment_source": assessment_source,
        "field_id": fid,
        "planting_id": pid,
        "execution_mode": exec_mode,
        "is_synthetic_imagery": is_synth,
        "imagery_status": imagery_status,
        "provenance_tag": prov_tag,
        "primary_acquisition_date": primary_date,
        "primary_scene_id": primary_scene,
        "primary_mean_ndvi": primary_ndvi,
        "usable_coverage_pct": usable_pct,
        "provider": provider,
        "latest_real_observed_acquisition_date": latest_date,
        "latest_real_observed_scene_id": latest_scene,
        "latest_real_passed_quality_checks": latest_passed,
        "latest_real_quality_note": latest_qnote,
        "primary_is_older_than_latest_seasonal": primary_older,
        "newer_scene_mean_ndvi": newer_ndvi,
        "newer_scene_usable_pct": newer_usable,
        "newer_scene_found": newer_found,
        "include_newer_ndvi": inc_newer,
        "rule_ids": [],
        "scene_ids": scene_ids,
        "summary_text": "\n".join(lines),
    }


def explain_crop_decision(
    active_plan: Optional[Dict[str, Any]],
    *,
    crop_key: str = "chickpea",
) -> Dict[str, Any]:
    """Explain the exact evaluated rules, gap cause, and one conditional follow-up for a crop."""
    ok, err, clean_args = validate_tool_request("explain_crop_decision", {"crop_key": crop_key})
    if not ok or clean_args is None:
        raise ValueError(err)
    norm_crop = clean_args["crop_key"]

    if not isinstance(active_plan, dict):
        return {
            "tool": "explain_crop_decision",
            "status": "unavailable",
            "field_id": None,
            "crop_key": norm_crop,
            "gap_cause": "no_active_plan",
            "followup_question": None,
            "rule_ids": [],
            "scene_ids": [],
            "summary_text": "No active pre-sowing plan is selected. Select or draw a Pune field under **Plan a crop** first.",
        }

    fid = active_plan.get("field_id")
    if not active_plan.get("geometry_validation_passed", True) or not active_plan.get("in_pilot"):
        return {
            "tool": "explain_crop_decision",
            "status": "unavailable",
            "field_id": fid,
            "crop_key": norm_crop,
            "gap_cause": "outside_pilot",
            "followup_question": None,
            "rule_ids": [],
            "scene_ids": [],
            "summary_text": active_plan.get(
                "pilot_message",
                "Detailed crop rule explanations are available for valid fields inside the Pune Rabi pilot.",
            ),
        }

    cand = next((c for c in (active_plan.get("candidates") or []) if c.get("crop_key") == norm_crop), None)
    if not cand:
        return {
            "tool": "explain_crop_decision",
            "status": "unavailable",
            "field_id": fid,
            "crop_key": norm_crop,
            "gap_cause": "crop_not_evaluated",
            "followup_question": None,
            "rule_ids": [],
            "scene_ids": [],
            "summary_text": f"No evaluated rule record found for `{norm_crop}` in the active plan.",
        }

    sources = cand.get("sources") or []
    rule_ids = [s["rule_id"] for s in sources if s.get("rule_id")]
    blank_sources = [s for s in sources if s.get("is_blank_in_source")]
    cond_sources = [s for s in sources if s.get("is_conditional_narrower")]
    sel_var = str(cand.get("selected_variety") or "Unknown")
    baseline_only = bool(active_plan.get("baseline_calendar_only", False))
    sowing_date_str = str(active_plan.get("sowing_date") or "")
    status = str(cand.get("status") or "")
    irrig = str(active_plan.get("irrigation") or "unknown")
    followup: Optional[str] = None
    reasons: List[str] = []

    if status == "Sources differ":
        gap_cause = "source_conflict"
        reasons.append(
            f"**{cand['crop']}** shows **Sources differ** under `{irrig.replace('_', ' ')}` and variety `{sel_var}` "
            f"on `{sowing_date_str}`: {cand['deciding_condition']}"
        )
        if cand.get("limitations"):
            reasons.append(cand["limitations"])
        if irrig == "unknown":
            followup = "Does this field have assured irrigation or is it rainfed?"
    elif status == "Depends on irrigation or moisture":
        gap_cause = "depends_on_irrigation"
        reasons.append(
            f"**{cand['crop']}** status depends on whether the field has assured irrigation or is rainfed "
            f"on `{sowing_date_str}`: {cand['deciding_condition']}."
        )
        followup = (
            f"Does this field have assured irrigation or is it rainfed? "
            f"(Answering changes the documented result for {cand['crop']}.)"
        )
    elif status == "Insufficient guidance":
        if blank_sources and baseline_only:
            gap_cause = "blank_district_calendar_baseline_only"
            reasons.append(
                f"Under **CRIDA Sec 1.12 Baseline Only**, **{cand['crop']}** is **Insufficient guidance** because the "
                f"ICAR-CRIDA Pune Section 1.12 table leaves `{irrig.replace('_', ' ')}` chickpea blank (`{blank_sources[0]['rule_id']}`). "
                "A blank cell means an unrecorded gap, not unsuitability."
            )
            reasons.append("MPKV variety guidance is currently excluded by your baseline-only source selection.")
            if irrig == "unknown":
                followup = (
                    "Does this field have assured irrigation or is it rainfed? "
                    "(Under CRIDA Section 1.12 Baseline Only, only rainfed chickpea has a documented window.)"
                )
        elif blank_sources and sel_var == "Unknown":
            gap_cause = "blank_district_calendar_and_unknown_variety"
            reasons.append(
                f"1. **Blank Pune district calendar cell:** ICAR-CRIDA Pune Section 1.12 (`{blank_sources[0]['rule_id']}`) "
                f"has no `{irrig.replace('_', ' ')}` sowing window for {cand['crop']}."
            )
            if cond_sources:
                var_names: List[str] = []
                for cs in cond_sources:
                    for vn in (cs.get("applicable_varieties") or []):
                        if vn not in var_names:
                            var_names.append(vn)
                var_list = ", ".join(var_names) if var_names else "documented MPKV varieties"
                reasons.append(
                    f"2. **Unknown variety:** Your intended variety is currently `Unknown`. "
                    f"Additional MPKV Rahuri rules (`{', '.join(s['rule_id'] for s in cond_sources)}`) cover only `{var_list}`."
                )
                # Ask follow-up ONLY if selecting one of those varieties resolves Insufficient guidance on this date
                try:
                    sow_d = date.fromisoformat(sowing_date_str[:10])
                    dec_d = date.fromisoformat(str(active_plan.get("decision_date") or sowing_date_str)[:10])
                    poly = active_plan.get("polygon_geojson")
                    if var_names and poly is not None:
                        alt = evaluate_pune_rabi_plan(
                            polygon_geojson=poly,
                            sowing_date=sow_d,
                            target_season=str(active_plan.get("target_season") or "rabi"),
                            irrigation=irrig,
                            decision_date=dec_d,
                            baseline_calendar_only=False,
                            varieties={**dict(active_plan.get("varieties") or {}), norm_crop: var_names[0]},
                        )
                        alt_c = next((c for c in alt["candidates"] if c["crop_key"] == norm_crop), None)
                        if alt_c and alt_c["status"] != status:
                            followup = (
                                f"Do you plan to sow one of the documented MPKV varieties ({var_list})? "
                                "Specifying one of those varieties resolves the guidance gap."
                            )
                    elif var_names:
                        followup = (
                            f"Do you plan to sow one of the documented MPKV varieties ({var_list})? "
                            "Specifying one of those varieties resolves the guidance gap."
                        )
                except Exception:
                    if var_names:
                        followup = f"Do you plan to sow `{var_list}`? Selecting a documented variety can resolve the gap."
        elif blank_sources and sel_var != "Unknown":
            gap_cause = "blank_district_calendar_and_uncovered_variety"
            reasons.append(
                f"1. **Blank Pune district calendar cell:** ICAR-CRIDA Pune Section 1.12 (`{blank_sources[0]['rule_id']}`) "
                f"has no `{irrig.replace('_', ' ')}` sowing window for {cand['crop']}."
            )
            reasons.append(
                f"2. **Uncovered variety (`{sel_var}`):** Documented MPKV Rahuri chickpea rules only cover `Chickpea-Vikas` and "
                f"`Chickpea-Vishwas`, so `{sel_var}` is outside documented guidance."
            )
            # Farmer already indicated an unlisted/uncovered variety; do not nag with a useless variety question
            followup = None
        else:
            gap_cause = "no_documented_rule"
            reasons.append(f"**{cand['crop']}** currently has insufficient guidance: {cand['deciding_condition']}")
    else:
        gap_cause = "resolved"
        reasons.append(
            f"**{cand['crop']}** guidance is **not insufficient** under the current settings — its status is **{status}** "
            f"({cand['deciding_condition']})."
        )

    lines = [
        f"Explanation for **{cand['crop']}** on field `{fid}` (`{sowing_date_str}`, {irrig.replace('_', ' ')}, "
        f"variety `{sel_var}`, {'Baseline Only' if baseline_only else 'CRIDA + MPKV'}):",
        *[f"- {r}" for r in reasons],
    ]
    if followup:
        lines.append(f"- **Follow-up question:** {followup}")

    return {
        "tool": "explain_crop_decision",
        "status": "ok",
        "field_id": fid,
        "crop_key": norm_crop,
        "crop": cand["crop"],
        "decision_status": status,
        "baseline_calendar_only": baseline_only,
        "selected_variety": sel_var,
        "gap_cause": gap_cause,
        "followup_question": followup,
        "rule_ids": rule_ids,
        "scene_ids": [],
        "summary_text": "\n".join(lines),
    }


def _deterministic_route_question(question: str) -> Tuple[Optional[str], Dict[str, Any], Optional[str]]:
    """Bounded deterministic intent matcher for offline free-text queries."""
    q = (question or "").strip().lower()
    if not q:
        return None, {}, "Enter a question or click one of the three field actions."

    # Out-of-scope checks before keyword matching (chemicals, yields, prices, arbitrary advice)
    if any(tok in q for tok in ("spray", "pesticide", "fungicide", "insecticide", "fertilizer", "price", "market", "mandi", "yield forecast")):
        return (
            None,
            {},
            "This bounded assistant cannot recommend chemicals, fertilizers, market prices, or yield predictions. "
            "Use the three verified field questions instead.",
        )

    if any(tok in q for tok in ("lose irrigation", "without irrigation", "no irrigation", "rainfed", "if irrigation")):
        tgt = "assured_irrigation" if ("assured" in q or "with irrigation" in q) else "rainfed"
        return "compare_planning_scenarios", {"target_irrigation": tgt}, None

    if any(tok in q for tok in ("newer", "november", "latest observation", "latest scene", "other date", "second date")) and "ndvi" in q:
        return "inspect_assessment", {"include_newer_ndvi": True}, None

    if any(tok in q for tok in ("which image", "ndvi", "scene", "satellite image", "which date", "coverage")):
        return "inspect_assessment", {"include_newer_ndvi": False}, None

    if any(tok in q for tok in ("chickpea", "gram", "chana", "insufficient", "why", "jowar", "wheat")):
        if "wheat" in q:
            ck = "wheat"
        elif "jowar" in q or "sorghum" in q:
            ck = "rabi_jowar"
        else:
            ck = "chickpea"
        return "explain_crop_decision", {"crop_key": ck}, None

    return (
        None,
        {},
        "I could not map that question to one of the three verified field tools "
        "(irrigation scenario comparison, assessment NDVI provenance, or crop guidance explanation).",
    )


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end >= start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Model output was not a JSON object.")
    return parsed


def _gemini_select_and_phrase(
    question: str,
    context_hint: str,
    *,
    phase: str,
    tool_output: Optional[Dict[str, Any]] = None,
) -> Any:
    """Execute bounded Gemini call for tool routing or grounded response phrasing."""
    import google.generativeai as genai

    api_key = config.get_gemini_api_key()
    if not api_key:
        raise RuntimeError("No Gemini API key configured.")
    genai.configure(api_key=api_key, transport="rest")
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    model = genai.GenerativeModel(model_name)

    if phase == "route":
        prompt = (
            "You are a bounded router for an agricultural field assistant.\n"
            "Select EXACTLY ONE JSON object for the farmer's question using ONLY these tools:\n"
            '1) {"tool": "compare_planning_scenarios", "args": {"target_irrigation": "rainfed" | "assured_irrigation" | "unknown"}}\n'
            '2) {"tool": "inspect_assessment", "args": {"include_newer_ndvi": true | false}}\n'
            '3) {"tool": "explain_crop_decision", "args": {"crop_key": "rabi_jowar" | "chickpea" | "wheat"}}\n'
            '4) {"tool": "unsupported", "args": {}, "reason": "<short reason>"}\n\n'
            f"Active context: {context_hint}\n"
            f"Farmer question: {question}\n"
            "Return JSON ONLY with keys tool and args."
        )
        resp = model.generate_content(prompt, request_options={"timeout": 10})
        return _extract_json_object(getattr(resp, "text", "") or "")

    prompt = (
        "You are a helpful agricultural assistant explaining verified field facts.\n"
        "Rewrite the verified tool output below into 2-5 plain farmer-friendly sentences/bullets.\n"
        "STRICT RULES:\n"
        "- Do NOT invent, alter, or transpose any date, window range, field ID, rule ID, scene ID, NDVI value, crop status, or follow-up.\n"
        "- For each crop comparison, quote the proposed condition's exact window dates for the proposed irrigation regime (do NOT attach assured_irrigation window dates to rainfed, or vice versa).\n"
        "- Include the exact causing rule ID(s) in backticks when citing rule changes or gaps.\n"
        "- Preserve whether data is preview-only, live, synthetic, fallback, insufficient, or unavailable.\n"
        "- Do NOT recommend pesticides, sprays, fertilizers, or chemical treatments.\n\n"
        f"Farmer question: {question}\n"
        f"Verified tool data (JSON): {json.dumps(tool_output, default=str)}\n"
    )
    resp = model.generate_content(prompt, request_options={"timeout": 12})
    text = (getattr(resp, "text", "") or "").strip()
    if not text:
        raise RuntimeError("Empty phrasing from Gemini model.")
    return text


def _run_tool_by_name(
    tool_name: str,
    clean_args: Dict[str, Any],
    *,
    active_plan: Optional[Dict[str, Any]],
    polygon_geojson: Optional[dict],
    active_result: Optional[Dict[str, Any]],
    saved_assessment: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    if tool_name == "compare_planning_scenarios":
        return compare_planning_scenarios(
            active_plan,
            polygon_geojson=polygon_geojson,
            target_irrigation=clean_args.get("target_irrigation", "rainfed"),
        )
    if tool_name == "inspect_assessment":
        return inspect_assessment(
            active_result,
            saved_assessment=saved_assessment,
            include_newer_ndvi=clean_args.get("include_newer_ndvi", False),
        )
    if tool_name == "explain_crop_decision":
        return explain_crop_decision(
            active_plan,
            crop_key=clean_args.get("crop_key", "chickpea"),
        )
    raise ValueError(f"Unsupported tool: {tool_name}")


def answer_field_question(
    question: str,
    *,
    active_plan: Optional[Dict[str, Any]] = None,
    polygon_geojson: Optional[dict] = None,
    active_result: Optional[Dict[str, Any]] = None,
    saved_assessment: Optional[Dict[str, Any]] = None,
    preset_action: Optional[Tuple[str, Dict[str, Any]]] = None,
    model_fixture: Optional[Dict[str, Any]] = None,
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Answer a farmer's field question using bounded Python tools and optional model routing."""
    active_fid = (
        (active_result or {}).get("field_id")
        or (active_plan or {}).get("field_id")
        or (saved_assessment or {}).get("field_id")
    )
    active_pid = (
        ((active_result or {}).get("planting_record") or {}).get("planting_id")
        or (saved_assessment or {}).get("planting_id")
    )

    # 1. Explicit offline clickable action — runs pure Python directly without any LLM call
    if preset_action is not None:
        t_name, t_args = preset_action
        ok, err, clean_args = validate_tool_request(t_name, t_args)
        if not ok or clean_args is None:
            return {
                "question": question,
                "resolved": False,
                "tool_used": None,
                "tool_args": {},
                "answer_markdown": f"Invalid action request: {err}",
                "answer_source": "Validation guard (invalid action)",
                "model_succeeded": None,
                "model_error": err,
                "field_id": active_fid,
                "planting_id": active_pid,
                "rule_ids": [],
                "scene_ids": [],
                "tool_output": None,
            }
        tool_out = _run_tool_by_name(
            t_name,
            clean_args,
            active_plan=active_plan,
            polygon_geojson=polygon_geojson,
            active_result=active_result,
            saved_assessment=saved_assessment,
        )
        return {
            "question": question,
            "resolved": tool_out.get("status") != "unavailable",
            "tool_used": t_name,
            "tool_args": clean_args,
            "answer_markdown": tool_out["summary_text"],
            "answer_source": "Offline verified Python tool (no AI model called)",
            "model_succeeded": None,
            "model_error": None,
            "field_id": tool_out.get("field_id") or active_fid,
            "planting_id": tool_out.get("planting_id") or active_pid,
            "rule_ids": list(tool_out.get("rule_ids") or []),
            "scene_ids": list(tool_out.get("scene_ids") or []),
            "tool_output": tool_out,
        }

    # 2. Free-text question routing: reproducible model_fixture -> live Gemini -> offline keyword fallback
    has_live_llm = use_llm and (model_fixture is None) and (not config.is_gemini_mock())
    using_fixture = use_llm and (model_fixture is not None)

    selected_tool: Optional[str] = None
    validated_args: Dict[str, Any] = {}
    routing_mode = "offline_keyword_router"
    model_succeeded: Optional[bool] = None
    model_error: Optional[str] = None
    phrased_text: Optional[str] = None

    if using_fixture or has_live_llm:
        context_hint = (
            f"field_id={active_fid}, has_plan={bool(active_plan)}, "
            f"has_assessment={bool(active_result or saved_assessment)}"
        )
        try:
            if using_fixture:
                routing_mode = "model_fixture"
                if model_fixture.get("raise_error"):
                    raise RuntimeError(str(model_fixture["raise_error"]))
                if model_fixture.get("raw_route_text") is not None:
                    route_obj = _extract_json_object(str(model_fixture["raw_route_text"]))
                else:
                    route_obj = dict(model_fixture.get("route") or {})
            else:
                routing_mode = "live_gemini"
                route_obj = _gemini_select_and_phrase(question, context_hint, phase="route")

            raw_tool = route_obj.get("tool")
            raw_args = route_obj.get("args") or {}
            if raw_tool == "unsupported":
                return {
                    "question": question,
                    "resolved": False,
                    "tool_used": None,
                    "tool_args": {},
                    "answer_markdown": (
                        f"I cannot answer that with the three verified field tools"
                        + (f" ({route_obj.get('reason')})." if route_obj.get("reason") else ".")
                        + " Use the three supported actions for irrigation comparison, NDVI provenance, or crop guidance explanations."
                    ),
                    "answer_source": (
                        "Model fixture router (question outside supported tools)"
                        if using_fixture
                        else "Live Gemini router (question outside supported tools)"
                    ),
                    "model_succeeded": True,
                    "model_error": None,
                    "field_id": active_fid,
                    "planting_id": active_pid,
                    "rule_ids": [],
                    "scene_ids": [],
                    "tool_output": None,
                }

            ok, val_err, clean_args = validate_tool_request(raw_tool, raw_args)
            if not ok or clean_args is None:
                raise ValueError(val_err)
            selected_tool = raw_tool
            validated_args = clean_args
            model_succeeded = True
        except Exception as exc:
            model_succeeded = False
            model_error = str(exc)
            return {
                "question": question,
                "resolved": False,
                "tool_used": None,
                "tool_args": {},
                "answer_markdown": (
                    f"Model routing unavailable or rejected ({model_error}). "
                    "Use the three verified offline quick-question buttons below — they work without a model."
                ),
                "answer_source": (
                    f"{'Model fixture' if using_fixture else 'Live Gemini'} failed / invalid tool request "
                    "(offline quick actions still available)"
                ),
                "model_succeeded": False,
                "model_error": model_error,
                "field_id": active_fid,
                "planting_id": active_pid,
                "rule_ids": [],
                "scene_ids": [],
                "tool_output": None,
            }
    else:
        det_tool, det_args, det_err = _deterministic_route_question(question)
        if det_tool is None:
            return {
                "question": question,
                "resolved": False,
                "tool_used": None,
                "tool_args": {},
                "answer_markdown": det_err or "Question could not be resolved.",
                "answer_source": "Offline keyword router (question outside supported tools)",
                "model_succeeded": None,
                "model_error": None,
                "field_id": active_fid,
                "planting_id": active_pid,
                "rule_ids": [],
                "scene_ids": [],
                "tool_output": None,
            }
        ok, val_err, clean_args = validate_tool_request(det_tool, det_args)
        if not ok or clean_args is None:
            return {
                "question": question,
                "resolved": False,
                "tool_used": None,
                "tool_args": {},
                "answer_markdown": val_err,
                "answer_source": "Offline validation guard",
                "model_succeeded": None,
                "model_error": val_err,
                "field_id": active_fid,
                "planting_id": active_pid,
                "rule_ids": [],
                "scene_ids": [],
                "tool_output": None,
            }
        selected_tool = det_tool
        validated_args = clean_args

    tool_out = _run_tool_by_name(
        selected_tool,
        validated_args,
        active_plan=active_plan,
        polygon_geojson=polygon_geojson,
        active_result=active_result,
        saved_assessment=saved_assessment,
    )

    if tool_out.get("status") == "unavailable":
        return {
            "question": question,
            "resolved": False,
            "tool_used": selected_tool,
            "tool_args": validated_args,
            "answer_markdown": tool_out["summary_text"],
            "answer_source": (
                "Offline keyword router + verified Python tool (no AI model configured)"
                if routing_mode == "offline_keyword_router"
                else f"{'Model fixture' if using_fixture else 'Live Gemini'} router -> verified Python tool (context unavailable)"
            ),
            "model_succeeded": model_succeeded,
            "model_error": model_error,
            "field_id": tool_out.get("field_id") or active_fid,
            "planting_id": tool_out.get("planting_id") or active_pid,
            "rule_ids": list(tool_out.get("rule_ids") or []),
            "scene_ids": list(tool_out.get("scene_ids") or []),
            "tool_output": tool_out,
        }

    if routing_mode == "offline_keyword_router":
        ans_md = tool_out["summary_text"]
        ans_src = "Offline keyword router + verified Python tool (no AI model configured)"
    else:
        try:
            if using_fixture:
                if model_fixture.get("phrase_error"):
                    raise RuntimeError(str(model_fixture["phrase_error"]))
                phrase_fn = model_fixture.get("phrase_fn")
                if callable(phrase_fn):
                    phrased_text = phrase_fn(tool_out)
                elif isinstance(model_fixture.get("phrase_text"), str):
                    phrased_text = model_fixture["phrase_text"]
                else:
                    phrased_text = tool_out["summary_text"]
                ans_src = "Model fixture phrasing grounded in verified Python tool output"
            else:
                phrased_text = _gemini_select_and_phrase(
                    question,
                    "",
                    phase="phrase",
                    tool_output=tool_out,
                )
                ans_src = "Live Gemini phrasing grounded in verified Python tool output"
            ans_md = phrased_text
        except Exception as exc:
            model_error = str(exc)
            model_succeeded = False
            ans_md = tool_out["summary_text"]
            ans_src = (
                f"{'Model fixture' if using_fixture else 'Live Gemini'} routing + deterministic Python fallback "
                f"(phrasing error: {model_error})"
            )

    return {
        "question": question,
        "resolved": True,
        "tool_used": selected_tool,
        "tool_args": validated_args,
        "answer_markdown": ans_md,
        "answer_source": ans_src,
        "model_succeeded": model_succeeded,
        "model_error": model_error,
        "field_id": tool_out.get("field_id") or active_fid,
        "planting_id": tool_out.get("planting_id") or active_pid,
        "rule_ids": list(tool_out.get("rule_ids") or []),
        "scene_ids": list(tool_out.get("scene_ids") or []),
        "tool_output": tool_out,
    }
