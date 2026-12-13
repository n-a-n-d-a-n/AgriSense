from ui.language import tr
import streamlit as st
from ui.fields_view import _render_my_fields_view
from ui.map_picker import (
    AOI_PRESETS,
    _render_map_and_field_picker,
    _render_selected_field_ribbon,
)
from ui.monitoring_view import _render_monitoring_view
from ui.planner_view import _render_crop_planner_view
from ui.session import (
    WORKFLOW_OPTIONS,
    WORKFLOW_VIEWS,
    _choose_workflow,
    _clear_active_handoff,
    _clear_assistant_state,
    _sync_state_defaults,
)
from ui.sidebar import _render_sidebar_technical_panel
from ui.theme import _inject_theme_css
from utils.geo import canonical_field_id, validate_field_geometry, validate_polygon
from utils.planting import validate_monitoring_handoff
from website.tour import field_tour
from website.navigation import team_url


def _render_top_destinations(*, compact: bool = False) -> str:
    st.markdown(
        """
        <div id="workspace" class="agri-hero" tabindex="-1">
          <div class="agri-kicker">AgriSense / Maharashtra</div>
          <h2 class="agri-hero-title">Field workspace.</h2>
          <div class="agri-hero-sub"><b>What can I do here?</b> Plan a crop before sowing, Monitor a field as it grows, or revisit a planting in My fields.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    workflow_mode = st.session_state["workflow_mode"]
    index = WORKFLOW_OPTIONS.index(workflow_mode)
    visit = st.session_state.get("_workflow_visit", 0)
    widget_key = f"workflow_choice_{visit}_{index}"
    with st.container(key="workflow_navigation"):
        st.radio(
            tr("Workflow"), WORKFLOW_OPTIONS, format_func=tr,
            index=index,
            horizontal=True, key=widget_key,
            on_change=_choose_workflow, args=(widget_key, visit),
            label_visibility="collapsed",
        )
    if not compact:
        coverage = {
            "Plan a crop": "Rabi sowing windows · 33 of 36 Maharashtra districts covered, including the Pune District pilot.",
            "Monitor a field": "Maharashtra · Dated Sentinel-2 observations or a synthetic demonstration.",
            "My fields": "Private workspace · Saved plantings, assessments, and portable JSON backups.",
            "Evaluation": "Scenario checks and classifier comparisons by evidence source.",
        }
        st.markdown(f'<div class="agri-hero-sub">{coverage[workflow_mode]}</div>', unsafe_allow_html=True)
    return workflow_mode


def main() -> None:
    if st.query_params.get("record"):
        from utils.shared_records import shared_record
        record = shared_record(st.query_params["record"])
        st.title("AgriSense · Shared field record")
        if record:
            st.json(record)
        else:
            st.info("Shared record unavailable.")
        st.html('<a href="?view=home" target="_self">AgriSense home</a>')
        return
    _sync_state_defaults()
    _inject_theme_css()
    _render_sidebar_technical_panel()

    active_ws = st.session_state.get("active_workspace_key", "")
    field_tour(
        key="field_tour",
        data={
            "view": st.query_params.get("view"),
            "workspaceKey": active_ws,
            "workflows": WORKFLOW_VIEWS,
            "teamUrl": team_url(active_ws),
        },
    )

    is_compact_res = (
        st.session_state.get("workflow_mode") == "Monitor a field"
        and bool(st.session_state.get("last_results"))
    )
    workflow_mode = _render_top_destinations(compact=is_compact_res)
    if workflow_mode == "Evaluation":
        from ui.evaluation import render_evaluation
        render_evaluation()
        return

    validated_handoff = None
    handoff_error = False
    active_handoff = st.session_state.get("active_monitoring_field")
    if workflow_mode == "Monitor a field" and active_handoff is not None:
        ok_h, msg_h, val_h = validate_monitoring_handoff(active_handoff)
        if ok_h and val_h:
            validated_handoff = val_h
        else:
            handoff_error = True
            st.error(f"Carried field record issue: {msg_h}")
            st.button(tr("Clear selected field"), key="clear_bad_handoff", on_click=_clear_active_handoff)

    restored_plan_field = st.session_state.get("restored_planner_field")

    # Map & Field Selection Stage (side-by-side collapsed bar after monitoring run so result map fits above 768px fold)
    collapse_picker = workflow_mode == "Monitor a field" and bool(st.session_state.get("last_results"))
    mon_ctrl_col = None
    if collapse_picker:
        col_top1, col_top2 = st.columns(2)
        mon_ctrl_col = col_top2
        with col_top1:
            with st.expander(tr("📍 Field & parcel selection (click to change)"), expanded=False):
                aoi_mode, preset_name, preset_poly, drawn_polygons = _render_map_and_field_picker(
                    workflow_mode,
                    active_ws,
                    validated_handoff,
                    restored_plan_field,
                    in_collapsed_expander=True,
                )
    else:
        aoi_mode, preset_name, preset_poly, drawn_polygons = _render_map_and_field_picker(
            workflow_mode,
            active_ws,
            validated_handoff,
            restored_plan_field,
            in_collapsed_expander=False,
        )

    current_drawn_fids = [canonical_field_id(p) for p in drawn_polygons]
    st.session_state["_last_drawn_fids"] = list(current_drawn_fids)

    # Check if user switched away from carried Monitor handoff or drew a new polygon replacing it
    if workflow_mode == "Monitor a field" and validated_handoff:
        just_activated = bool(st.session_state.pop("_handoff_just_activated", False))
        origin_aoi = active_handoff.get("source_aoi_mode") if active_handoff else None
        origin_preset = active_handoff.get("source_preset_name") if active_handoff else None
        switched_aoi = (not just_activated) and (
            (origin_aoi and aoi_mode != origin_aoi)
            or (aoi_mode == "Quick regional preset" and origin_preset and preset_name != origin_preset)
        )
        handoff_snap = st.session_state.get("_handoff_drawn_snapshot")
        drew_replacement = bool(
            drawn_polygons
            and (handoff_snap is None or current_drawn_fids != handoff_snap)
            and current_drawn_fids[-1] != validated_handoff["field_id"]
        )
        if switched_aoi or drew_replacement:
            st.session_state.pop("active_monitoring_field", None)
            st.session_state.pop("last_results", None)
            st.session_state.pop("_last_results_fids", None)
            _clear_assistant_state()
            validated_handoff = None
        elif drawn_polygons:
            st.session_state["_handoff_drawn_snapshot"] = list(current_drawn_fids)

    if workflow_mode == "Plan a crop" and restored_plan_field and drawn_polygons:
        planner_snap = st.session_state.get("_planner_drawn_snapshot")
        if planner_snap is None or current_drawn_fids != planner_snap:
            if current_drawn_fids[-1] != restored_plan_field.get("field_id"):
                st.session_state.pop("restored_planner_field", None)
                _clear_assistant_state()
                restored_plan_field = None
            else:
                st.session_state["_planner_drawn_snapshot"] = list(current_drawn_fids)

    # Resolve active areas list
    areas_to_run = []
    if workflow_mode == "Monitor a field" and validated_handoff:
        areas_to_run.append((validated_handoff["field_label"], validated_handoff["polygon_geojson"]))
    elif workflow_mode == "Monitor a field" and handoff_error:
        areas_to_run = []
    elif workflow_mode == "Plan a crop" and restored_plan_field and (
        aoi_mode == "Manual map drawing" or st.session_state.get("_planner_drawn_snapshot") is not None
    ):
        use_new_drawing = (
            drawn_polygons
            and current_drawn_fids != (st.session_state.get("_planner_drawn_snapshot") or [])
            and aoi_mode == "Manual map drawing"
        )
        if use_new_drawing:
            for i, p in enumerate(drawn_polygons, start=1):
                areas_to_run.append((f"Field {i}", p))
        else:
            areas_to_run.append((
                restored_plan_field.get("field_name") or restored_plan_field["field_id"],
                restored_plan_field["polygon_geojson"],
            ))
    elif aoi_mode == "Quick regional preset" and workflow_mode in ("Plan a crop", "Monitor a field"):
        if preset_poly:
            areas_to_run.append((f"Preset: {preset_name} ({AOI_PRESETS[preset_name]['district']})", preset_poly))
    elif workflow_mode in ("Plan a crop", "Monitor a field"):
        for i, p in enumerate(drawn_polygons, start=1):
            areas_to_run.append((f"Area {i}", p))

    # Clear stale monitoring results & downloads whenever selected field is cleared or replaced
    current_target_fids = tuple(canonical_field_id(p) for _, p in areas_to_run)
    if (
        workflow_mode == "Monitor a field"
        and "last_results" in st.session_state
        and st.session_state.get("_last_results_fids") is not None
        and current_target_fids != st.session_state.get("_last_results_fids")
    ):
        st.session_state.pop("last_results", None)
        st.session_state.pop("_last_results_fids", None)
        _clear_assistant_state()
        st.rerun()

    # Persistent selected-field bar across planning & monitoring (inline in result header after monitoring run)
    if workflow_mode in ("Plan a crop", "Monitor a field") and areas_to_run and not collapse_picker:
        active_lbl, active_poly = areas_to_run[-1] if aoi_mode == "Manual map drawing" else areas_to_run[0]
        active_fid = canonical_field_id(active_poly)
        v_ok, _, = validate_polygon(active_poly)
        sel_area_ha = (
            validated_handoff.get("area_ha")
            if validated_handoff and validated_handoff.get("field_id") == active_fid
            else (
                restored_plan_field.get("area_ha")
                if restored_plan_field and restored_plan_field.get("field_id") == active_fid
                else None
            )
        )
        if sel_area_ha is None and v_ok:
            from utils.geo import validate_field_geometry
            sel_area_ha = validate_field_geometry(active_poly, restrict_to_maharashtra=False).get("area_ha")
        sel_name = (
            (validated_handoff.get("planting_record") or {}).get("field_name")
            if validated_handoff and validated_handoff.get("field_id") == active_fid
            else (
                restored_plan_field.get("field_name")
                if restored_plan_field and restored_plan_field.get("field_id") == active_fid
                else (active_lbl if aoi_mode == "Quick regional preset" else None)
            )
        )
        sel_dist = AOI_PRESETS[preset_name]["district"] if aoi_mode == "Quick regional preset" and preset_name else (
            validated_handoff.get("district") if validated_handoff else (
                restored_plan_field.get("district") if restored_plan_field else (
                    (st.session_state.get("last_plan") or {}).get("district")
                    if (st.session_state.get("last_plan") or {}).get("field_id") == active_fid
                    else None
                )
            )
        )
        _render_selected_field_ribbon(
            field_id=active_fid,
            field_name=sel_name,
            area_ha=sel_area_ha,
            district=sel_dist,
            can_clear=True,
        )

    if not collapse_picker:
        st.divider()

    if workflow_mode == "My fields":
        _render_my_fields_view(active_ws)
    elif workflow_mode == "Plan a crop":
        _render_crop_planner_view(active_ws, aoi_mode, preset_name, areas_to_run, restored_plan_field)
    else:
        _render_monitoring_view(
            active_ws,
            aoi_mode,
            preset_name,
            areas_to_run,
            validated_handoff,
            handoff_error,
            controls_container=mon_ctrl_col,
        )
