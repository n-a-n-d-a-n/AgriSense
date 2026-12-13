from ui.language import tr
import hashlib
import streamlit as st
from utils.field_assistant import answer_field_question
from utils.i18n import assistant_answer
from utils.planting import build_monitoring_summary


def _sync_assistant_context(context_sig: str) -> str:
    if st.session_state.get("assistant_context_sig") != context_sig:
        st.session_state["assistant_context_sig"] = context_sig
        st.session_state.pop("assistant_last_response", None)
        st.session_state.pop("assistant_question_input", None)
    return hashlib.sha256(context_sig.encode("utf-8")).hexdigest()[:10]


def _render_field_assistant_panel(
    *,
    workflow: str,
    context_sig: str,
    field_id: str | None,
    active_plan: dict | None = None,
    polygon_geojson: dict | None = None,
    active_result: dict | None = None,
    saved_assessment: dict | None = None,
    planting_record: dict | None = None,
    widget_prefix: str = "main",
) -> None:
    sig_hash = _sync_assistant_context(context_sig)
    eff_plan = (
        {**active_plan, "polygon_geojson": polygon_geojson}
        if (active_plan and polygon_geojson and not active_plan.get("polygon_geojson"))
        else active_plan
    )
    eff_pid = (
        (planting_record or {}).get("planting_id")
        or ((active_result or {}).get("planting_record") or {}).get("planting_id")
        or (saved_assessment or {}).get("planting_id")
    )
    primary_d = None
    latest_d = None
    if active_result and not active_result.get("error"):
        ms = active_result.get("monitoring_summary") or build_monitoring_summary(active_result)
        primary_d = ms.get("primary_acquisition_date")
        latest_d = ms.get("latest_real_observed_acquisition_date")
    elif saved_assessment:
        primary_d = saved_assessment.get("primary_acquisition_date")
        latest_d = saved_assessment.get("latest_real_observed_acquisition_date")
    has_newer_obs = bool(primary_d and latest_d and primary_d != latest_d)

    with st.container(border=True):
        st.subheader(tr("💬 Ask about this field"))
        ctx_parts = [f"Field `{field_id or 'None'}`"]
        if eff_pid:
            ctx_parts.append(f"Planting `{eff_pid}`")
        if workflow == "Plan a crop" and eff_plan:
            ctx_parts.append(f"Intended sowing `{eff_plan.get('sowing_date')}`")
        elif primary_d:
            ctx_parts.append(f"Primary image `{primary_d}`")
        st.caption("Context: " + " · ".join(ctx_parts))

        if workflow == "Plan a crop":
            quick_buttons = [
                (
                    "lose_irrigation",
                    "What changes if I lose irrigation?",
                    ("compare_planning_scenarios", {"target_irrigation": "rainfed"}),
                ),
                (
                    "why_chickpea_insufficient",
                    "Why is chickpea guidance insufficient?",
                    ("explain_crop_decision", {"crop_key": "chickpea"}),
                ),
                (
                    "which_image_ndvi",
                    "Which image gave me this NDVI?",
                    ("inspect_assessment", {"include_newer_ndvi": False}),
                ),
            ]
        else:
            quick_buttons = [
                (
                    "which_image_ndvi",
                    "Which image gave me this NDVI?",
                    ("inspect_assessment", {"include_newer_ndvi": False}),
                ),
            ]
            if has_newer_obs:
                quick_buttons.append(
                    (
                        "which_image_ndvi_newer",
                        "What is NDVI for newer observation date?",
                        ("inspect_assessment", {"include_newer_ndvi": True}),
                    )
                )
            quick_buttons.extend(
                [
                    (
                        "lose_irrigation",
                        "What changes if I lose irrigation?",
                        ("compare_planning_scenarios", {"target_irrigation": "rainfed"}),
                    ),
                    (
                        "why_chickpea_insufficient",
                        "Why is chickpea guidance insufficient?",
                        ("explain_crop_decision", {"crop_key": "chickpea"}),
                    ),
                ]
            )

        st.caption(tr("Quick offline checks (always available without AI model):"))
        for action_id, btn_label, tool_spec in quick_buttons:
            if st.button(
                tr(btn_label),
                key=f"assist_btn_{widget_prefix}_{action_id}_{sig_hash}",
                use_container_width=True,
            ):
                resp = answer_field_question(
                    btn_label,
                    active_plan=eff_plan,
                    polygon_geojson=polygon_geojson,
                    active_result=active_result,
                    saved_assessment=saved_assessment,
                    preset_action=tool_spec,
                    use_llm=False,
                )
                st.session_state["assistant_last_response"] = resp

        q_text = st.text_input(
            tr("Or ask your own question"),
            key=f"assist_q_{widget_prefix}_{sig_hash}",
            placeholder="e.g., What changes if I lose irrigation?",
        )
        if st.button(tr("Ask"), key=f"assist_submit_{widget_prefix}_{sig_hash}", use_container_width=True):
            if not (q_text or "").strip():
                st.warning(tr("Enter a question above or click one of the quick buttons."))
            else:
                resp = answer_field_question(
                    q_text.strip(),
                    active_plan=eff_plan,
                    polygon_geojson=polygon_geojson,
                    active_result=active_result,
                    saved_assessment=saved_assessment,
                    use_llm=True,
                )
                st.session_state["assistant_last_response"] = resp

        last_resp = st.session_state.get("assistant_last_response")
        if last_resp:
            with st.container(border=True):
                from ui.language import listen
                language = st.session_state.get("language", "en")
                answer = assistant_answer(last_resp, language)
                st.markdown(answer)
                listen(answer, f"speech-answer-{widget_prefix}-{sig_hash}", language)
                st.caption(f"**Answer source:** {last_resp.get('answer_source') or 'Unknown'}")
                with st.expander(tr("How this answer was obtained"), expanded=False):
                    rule_txt = ", ".join(last_resp.get("rule_ids") or []) or "None"
                    scene_txt = ", ".join(last_resp.get("scene_ids") or []) or "None"
                    st.markdown(
                        f"- **Tool used:** `{last_resp.get('tool_used') or 'None'}`\n"
                        f"- **Field ID:** `{last_resp.get('field_id') or 'None'}`\n"
                        f"- **Planting ID:** `{last_resp.get('planting_id') or 'None'}`\n"
                        f"- **Rule IDs:** `{rule_txt}`\n"
                        f"- **Scene IDs:** `{scene_txt}`\n"
                        f"- **Answer source:** {last_resp.get('answer_source') or 'Unknown'}"
                    )
                    if last_resp.get("model_error"):
                        st.caption(f"Model note: {last_resp['model_error']}")
