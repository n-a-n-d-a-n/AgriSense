import streamlit as st
from datetime import date
from utils.field_store import generate_private_workspace_key, normalize_workspace_key
from utils.planting import build_handoff_payload


WORKFLOW_VIEWS = {
    "plan": "Plan a crop",
    "monitor": "Monitor a field",
    "fields": "My fields",
    "evaluation": "Evaluation",
}
WORKFLOW_OPTIONS = list(WORKFLOW_VIEWS.values())


_LEGACY_WORKFLOW_MAP = {
    "Plan next crop": "Plan a crop",
    "Monitor standing crop": "Monitor a field",
}


def _sync_state_defaults() -> None:
    qp_ws = st.query_params.get("ws")
    if isinstance(qp_ws, list):
        qp_ws = qp_ws[0] if qp_ws else ""
    norm_qp = normalize_workspace_key(qp_ws) if qp_ws else None
    if norm_qp and norm_qp != st.session_state.get("active_workspace_key"):
        st.session_state["active_workspace_key"] = norm_qp
        st.session_state["myfields_ws_input"] = norm_qp
    if "active_workspace_key" not in st.session_state:
        st.session_state["active_workspace_key"] = ""

    raw_wf = st.session_state.get("workflow_mode")
    view = st.query_params.get("view")
    if view != st.session_state.get("_last_view") or raw_wf is None:
        # An embedded map can send a late rerun with the previous radio state,
        # even after Back has returned to a view with the same name.
        st.session_state["_workflow_visit"] = st.session_state.get("_workflow_visit", 0) + 1
        st.session_state["workflow_mode"] = WORKFLOW_VIEWS.get(view, WORKFLOW_OPTIONS[0])
    elif raw_wf in _LEGACY_WORKFLOW_MAP:
        st.session_state["workflow_mode"] = _LEGACY_WORKFLOW_MAP[raw_wf]
    elif raw_wf not in WORKFLOW_OPTIONS:
        st.session_state["workflow_mode"] = WORKFLOW_VIEWS.get(view, WORKFLOW_OPTIONS[0])
    st.session_state["_last_view"] = view

    if "aoi_mode" not in st.session_state:
        st.session_state["aoi_mode"] = st.session_state.get("_last_aoi_mode", "Manual map drawing")
    if "map_render_nonce" not in st.session_state:
        st.session_state["map_render_nonce"] = 0


def _sync_workflow_url() -> None:
    workflow = st.session_state["workflow_mode"]
    view = next(view for view, label in WORKFLOW_VIEWS.items() if label == workflow)
    if st.query_params.get("view") != view:
        st.query_params["view"] = view


def _choose_workflow(widget_key, visit) -> None:
    # A late widget event from the page we just left must not rewrite history.
    if (visit == st.session_state.get("_workflow_visit", 0)
            and st.query_params.get("view") == st.session_state.get("_last_view")):
        st.session_state["workflow_mode"] = st.session_state[widget_key]
        _sync_workflow_url()


def _clear_assistant_state() -> None:
    st.session_state.pop("assistant_last_response", None)
    st.session_state.pop("assistant_context_sig", None)
    st.session_state.pop("assistant_question_input", None)


def _activate_monitoring_handoff(
    plan_obj,
    poly_obj,
    rec_obj,
    src_aoi_mode=None,
    src_preset=None,
) -> None:
    payload = build_handoff_payload(plan_obj, poly_obj, rec_obj)
    target_aoi = src_aoi_mode or "Manual map drawing"
    payload["source_aoi_mode"] = target_aoi
    payload["source_preset_name"] = src_preset
    st.session_state["active_monitoring_field"] = payload
    st.session_state["workflow_mode"] = "Monitor a field"
    _sync_workflow_url()
    st.session_state["aoi_mode"] = target_aoi
    st.session_state["_last_aoi_mode"] = target_aoi
    st.session_state["_handoff_just_activated"] = True
    st.session_state["_handoff_drawn_snapshot"] = list(st.session_state.get("_last_drawn_fids") or [])
    st.session_state.pop("last_results", None)
    st.session_state.pop("_last_results_fids", None)
    _clear_assistant_state()


def _load_saved_into_planner(rec_obj) -> None:
    st.session_state["restored_planner_field"] = dict(rec_obj)
    st.session_state["workflow_mode"] = "Plan a crop"
    _sync_workflow_url()
    st.session_state["aoi_mode"] = "Manual map drawing"
    st.session_state["_last_aoi_mode"] = "Manual map drawing"
    st.session_state["_planner_drawn_snapshot"] = list(st.session_state.get("_last_drawn_fids") or [])
    st.session_state.pop("last_results", None)
    st.session_state.pop("_last_results_fids", None)
    _clear_assistant_state()


def _clear_active_handoff() -> None:
    st.session_state.pop("active_monitoring_field", None)
    st.session_state.pop("restored_planner_field", None)
    st.session_state.pop("last_results", None)
    st.session_state.pop("_last_results_fids", None)
    st.session_state.pop("last_plan", None)
    _clear_assistant_state()
    st.session_state["aoi_mode"] = "Manual map drawing"
    st.session_state["_last_aoi_mode"] = "Manual map drawing"
    st.session_state["_last_drawn_fids"] = []
    st.session_state.pop("_last_drawn_polys", None)
    st.session_state.pop("_saved_drawn_polys", None)
    st.session_state.pop("_drawn_map_instance_id", None)
    st.session_state.pop("_drawn_instance_had_live", None)
    st.session_state["map_render_nonce"] = int(st.session_state.get("map_render_nonce", 0)) + 1


def _open_workspace(input_widget_key: str) -> None:
    raw = st.session_state.get(input_widget_key, "")
    norm = normalize_workspace_key(raw)
    if norm:
        st.session_state["active_workspace_key"] = norm
        st.session_state[input_widget_key] = norm
        try:
            st.query_params["ws"] = norm
        except Exception:
            pass
        st.session_state.pop("_ws_input_error", None)
    else:
        st.session_state["_ws_input_error"] = (
            "Enter a valid workspace key (3-64 characters: letters, digits, hyphens, underscores)."
        )


def _create_new_workspace(input_widget_key: str) -> None:
    new_key = generate_private_workspace_key()
    st.session_state["active_workspace_key"] = new_key
    st.session_state[input_widget_key] = new_key
    st.session_state["myfields_ws_input"] = new_key
    try:
        st.query_params["ws"] = new_key
    except Exception:
        pass
    st.session_state.pop("_ws_input_error", None)


def _close_workspace() -> None:
    st.session_state["active_workspace_key"] = ""
    st.session_state["myfields_ws_input"] = ""
    st.session_state.pop("_ws_input_error", None)
    try:
        if "ws" in st.query_params:
            del st.query_params["ws"]
    except Exception:
        pass


def _load_oct_20_demo() -> None:
    d_oct20 = date(date.today().year, 10, 20)
    st.session_state["plan_sowing_date"] = d_oct20
    st.session_state["plan_sowing_date_widget"] = d_oct20
