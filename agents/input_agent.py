"""
Input/Validation Agent
-----------------------
Judges whether the farmer's drawn AOI was clearly observed using field-level
pixel quality (index_usable_pixel_pct and index_usable_pixels over aoi_pixels),
keeping "could we see the field?" separate from "did it contain crop canopy?".
Triggers bounded graph retries with untried scenes or terminates with
'insufficient_clear_imagery' when all candidates/attempts are exhausted.
"""
from agents.state import PipelineState

MAX_QUERY_ATTEMPTS = 3
MIN_FIELD_USABLE_PCT = 20.0  # Denominator: aoi_pixels (clear + valid non-cloud/shadow/nodata)


def _min_required_field_pixels(aoi_pixels: int | None) -> int:
    if not aoi_pixels or aoi_pixels <= 0:
        return 15
    return min(min(30, max(15, int(0.10 * aoi_pixels))), aoi_pixels)


def input_agent(state: PipelineState) -> PipelineState:
    if state.get("error"):
        return state

    attempts = state.get("query_attempts", 1)
    prov = state.get("provenance") or {}
    scene_id = prov.get("scene_id")
    acq_date = prov.get("acquisition_date")
    acq_short = str(acq_date).split("T")[0] if acq_date else None
    tile_cloud = state.get("cloud_cover_pct")
    qm = state.get("quality_metrics") or {}
    pc = state.get("pixel_counts") or {}
    history = list(state.get("attempt_history") or [])

    if state.get("no_untried_scenes"):
        note = "Insufficient clear imagery for this field."
        history.append({
            "attempt": attempts,
            "scene_id": None,
            "acquisition_date": None,
            "tile_cloud_pct": None,
            "field_usable_pct": None,
            "field_usable_pixels": None,
            "outcome": "insufficient_clear_imagery",
            "reason": "No untried scenes remained in the widened search window.",
        })
        return {
            **state,
            "imagery_ok": False,
            "imagery_status": "insufficient_clear_imagery",
            "attempt_history": history,
            "validation_notes": note,
        }

    field_usable_pct = qm.get("index_usable_pixel_pct")
    field_usable_pixels = pc.get("index_usable_pixels")
    aoi_pixels = pc.get("aoi_pixels")

    # Missing field-level quality metadata must remain unknown (never fabricated)
    if field_usable_pct is None:
        note = "Field-level quality metadata unavailable (unknown); proceeding with caution."
        history.append({
            "attempt": attempts,
            "scene_id": scene_id,
            "acquisition_date": acq_short,
            "tile_cloud_pct": tile_cloud,
            "field_usable_pct": None,
            "field_usable_pixels": None,
            "outcome": "accepted_quality_unknown",
            "reason": "Missing field-level quality metadata.",
        })
        return {
            **state,
            "imagery_ok": True,
            "imagery_status": "accepted_quality_unknown",
            "attempt_history": history,
            "validation_notes": note,
        }

    min_pixels = _min_required_field_pixels(aoi_pixels)
    has_enough_pixels = (field_usable_pixels is None) or (field_usable_pixels >= min_pixels)
    is_field_clear = (field_usable_pct >= MIN_FIELD_USABLE_PCT) and has_enough_pixels

    if is_field_clear:
        if attempts > 1:
            reason = f"Earlier scene used because the field was obscured on the first date ({field_usable_pct:.1f}% clear AOI pixels)."
        else:
            reason = f"Field clearly observed ({field_usable_pct:.1f}% clear AOI pixels)."
        history.append({
            "attempt": attempts,
            "scene_id": scene_id,
            "acquisition_date": acq_short,
            "tile_cloud_pct": tile_cloud,
            "field_usable_pct": round(float(field_usable_pct), 1),
            "field_usable_pixels": field_usable_pixels,
            "outcome": "accepted",
            "reason": reason,
        })
        return {
            **state,
            "imagery_ok": True,
            "imagery_status": "accepted",
            "attempt_history": history,
            "validation_notes": reason,
        }

    # Field is obscured by clouds/shadows/nodata
    if attempts < MAX_QUERY_ATTEMPTS:
        reason = (
            f"Field obscured ({field_usable_pct:.1f}% clear AOI pixels < {MIN_FIELD_USABLE_PCT:.0f}% "
            f"on attempt {attempts}/{MAX_QUERY_ATTEMPTS}) — retrying with an earlier date range."
        )
        history.append({
            "attempt": attempts,
            "scene_id": scene_id,
            "acquisition_date": acq_short,
            "tile_cloud_pct": tile_cloud,
            "field_usable_pct": round(float(field_usable_pct), 1),
            "field_usable_pixels": field_usable_pixels,
            "outcome": "retry",
            "reason": reason,
        })
        return {
            **state,
            "imagery_ok": False,
            "imagery_status": "retry",
            "attempt_history": history,
            "validation_notes": reason,
        }

    reason = (
        f"Insufficient clear imagery for this field. All {attempts} attempts were obscured "
        f"(latest: {field_usable_pct:.1f}% clear AOI pixels)."
    )
    history.append({
        "attempt": attempts,
        "scene_id": scene_id,
        "acquisition_date": acq_short,
        "tile_cloud_pct": tile_cloud,
        "field_usable_pct": round(float(field_usable_pct), 1),
        "field_usable_pixels": field_usable_pixels,
        "outcome": "insufficient_clear_imagery",
        "reason": reason,
    })
    return {
        **state,
        "imagery_ok": False,
        "imagery_status": "insufficient_clear_imagery",
        "attempt_history": history,
        "validation_notes": "Insufficient clear imagery for this field.",
    }


def should_retry(state: PipelineState) -> str:
    """Conditional edge function used by the LangGraph graph."""
    if state.get("error"):
        return "end"
    if state.get("imagery_status") == "insufficient_clear_imagery":
        return "insufficient"
    return "retry" if state.get("imagery_ok") is False else "continue"
