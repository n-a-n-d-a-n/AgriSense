from ui.language import tr
import html
import json
from utils.i18n import plan_summary
import pandas as pd
import streamlit as st
from agents.planning_graph import run_planning_graph
from datetime import date, datetime
from ui.assistant_panel import _render_field_assistant_panel
from ui.session import (
    _activate_monitoring_handoff,
    _clear_assistant_state,
    _create_new_workspace,
    _load_oct_20_demo,
    _select_workspace,
)
from ui.theme import _badge_html
from utils.crop_planner import (
    CROP_LABELS,
    VARIETY_OPTIONS,
    build_planning_report_markdown,
)
from utils.field_store import (
    compute_planting_id,
    generate_private_workspace_key,
    list_saved_plantings,
    normalize_workspace_key,
    save_planting_to_workspace,
    serialize_planting_export,
)
from utils.geo import format_area_ha
from utils.maharashtra_rabi_rules import get_maharashtra_district_coverage_table
from utils.maharashtra_kharif_rules import kharif_coverage
from utils.pdfexport import build_pdf
from utils.planting import (
    PLANTING_CROP_OPTIONS,
    SESSION_LIFETIME_NOTICE,
    build_planting_record,
    get_app_current_date,
)


def _render_crop_planner_view(
    active_ws: str,
    aoi_mode: str,
    preset_name: str | None,
    areas_to_run: list,
    restored_plan_field: dict | None,
) -> None:
    if not areas_to_run:
        st.session_state.pop("last_plan", None)
        st.session_state.pop("last_plan_polygon", None)
        _clear_assistant_state()
        st.info(
            "No field selected yet. Draw your Pune field boundary on the map above (or pick **Pune (Baramati)** "
            "under Quick regional preset) to check documented sowing windows."
        )
        return

    field_label, plan_poly = areas_to_run[-1] if aoi_mode == "Manual map drawing" else areas_to_run[0]

    # Step 2: Farmer planning inputs
    st.subheader(tr("2. Sowing Date & Irrigation Inputs"))
    with st.container(border=True):
        if "plan_sowing_date_widget" not in st.session_state:
            st.session_state["plan_sowing_date_widget"] = st.session_state.get("plan_sowing_date", date.today())

        col_in1, col_in2, col_in3 = st.columns(3)
        with col_in1:
            target_season = st.selectbox(
                tr("Target crop season"),
                ["rabi", "kharif"],
                index=0,
                format_func=lambda s: tr(s.title()),
                help="Select your target season (October sowing can still target Rabi).",
            )
        with col_in2:
            sowing_date = st.date_input(
                tr("Intended sowing date"),
                key="plan_sowing_date_widget",
            )
            st.button(
                tr("Demo: Try Pune 20 Oct Rabi example"),
                on_click=_load_oct_20_demo,
                use_container_width=True,
                help="Demonstration sample only: sets intended sowing date to 20 October for Pune Rabi comparison (does not record a planting).",
            )
        with col_in3:
            irrigation_choice = st.radio(
                tr("Irrigation availability"),
                ["Rainfed", "Assured irrigation", "Unknown"], format_func=tr,
                index=2,
            )

        selected_varieties = {c: "Unknown" for c in VARIETY_OPTIONS}
        with st.expander(tr("Optional: Specify intended varieties & reference scope"), expanded=False):
            decision_date = st.date_input(
                tr("Decision date"),
                value=date.today(),
                key="plan_decision_date",
                help="Date when evaluating dated advisories.",
            )
            source_options = ["CRIDA Sec 1.12 Baseline Only"]
            if target_season == "rabi":
                source_options.insert(0, "CRIDA Sec 1.12 + MPKV Variety Guidance")
            source_choice = st.radio(
                tr("Reference sources"),
                source_options, format_func=tr,
                index=0,
            )
            baseline_only_choice = source_choice == "CRIDA Sec 1.12 Baseline Only"
            if target_season == "kharif":
                baseline_only_choice = True
                selected_varieties = {}
            if not baseline_only_choice:
                v_cols = st.columns(len(VARIETY_OPTIONS))
                for col_v, (c_key, opts) in zip(v_cols, VARIETY_OPTIONS.items()):
                    with col_v:
                        selected_varieties[c_key] = st.selectbox(
                            tr("{crop} variety").format(crop=tr(CROP_LABELS[c_key])),
                            opts, format_func=tr,
                            index=0,
                            key=f"var_{c_key}",
                        )

    plan = run_planning_graph(
        polygon_geojson=plan_poly,
        sowing_date=sowing_date,
        target_season=target_season,
        irrigation=irrigation_choice,
        decision_date=decision_date,
        baseline_calendar_only=baseline_only_choice,
        varieties=selected_varieties,
        field_label=field_label,
        use_llm=st.session_state.get("language", "en") == "en",
    )
    st.session_state["last_plan"] = plan
    st.session_state["last_plan_polygon"] = plan_poly
    if plan.get("in_pilot") and st.checkbox(tr("Show seven-day rainfall forecast"), key="planner_forecast"):
        from utils.weather import forecast_notice, get_forecast
        forecast = st.cache_data(ttl=1800, show_spinner=False)(get_forecast)(
            plan["centroid_lat"], plan["centroid_lon"])
        if forecast:
            st.dataframe(pd.DataFrame(forecast), hide_index=True)
            notice = forecast_notice(forecast, sowing_date)
            if notice:
                st.warning(notice)
        else:
            st.caption(tr("Forecast unavailable."))
    language = st.session_state.get("language", "en")
    if language != "en":
        st.markdown(plan_summary(plan, language))

    def _render_trace_and_coverage(cur_plan: dict) -> None:
        trace_steps = cur_plan.get("execution_trace") or []
        if trace_steps:
            with st.expander(tr("LangGraph execution trace (planning orchestration)"), expanded=False):
                for idx_t, stp in enumerate(trace_steps, start=1):
                    st.markdown(
                        f"{idx_t}. **`{stp.get('node')}`** [`{stp.get('branch')}`] — {stp.get('detail')}"
                    )
        if target_season == "kharif":
            with st.expander(tr("Kharif district coverage")):
                st.dataframe(kharif_coverage()["rows"], hide_index=True)
            return
        cov = get_maharashtra_district_coverage_table()
        with st.expander(
            tr("Maharashtra 36-district Rabi coverage ({covered} / {total} districts covered)").format(covered=cov["covered_districts"], total=cov["total_districts"]),
            expanded=False,
        ):
            st.caption(
                f"**{cov['covered_districts']} / {cov['total_districts']} districts covered** using ICAR-CRIDA Section 1.12 "
                f"and regionally scoped SAU guidance; **{cov['gap_districts']} evidence gaps** explicitly documented."
            )
            st.dataframe(pd.DataFrame(cov["rows"]), use_container_width=True, hide_index=True)

    if not plan.get("geometry_validation_passed", True):
        st.error(f"Field boundary check failed: {plan['pilot_message']}")
        _render_trace_and_coverage(plan)
        return
    if not plan["in_pilot"]:
        st.warning(plan["pilot_message"])
        expl = plan.get("explanation") or {}
        if language == "en" and expl.get("explanation_markdown"):
            with st.container(border=True):
                st.markdown(expl["explanation_markdown"])
                st.caption(
                    f"Explanation path: `{expl.get('explanation_mode', 'langchain-template-fallback')}` "
                    f"({expl.get('langchain_pipeline', 'ChatPromptTemplate | RunnableLambda')})"
                )
        _render_trace_and_coverage(plan)
        return
    if plan.get("geometry_warnings"):
        st.warning(" · ".join(plan["geometry_warnings"]))

    # Step 3: Crop Decision Lead & Concise Cards beside "Ask about this field"
    st.subheader(tr("3. Documented Crop Decisions for Your Field"))
    area_disp = format_area_ha(plan.get("area_ha"))
    m2_disp = f"{plan['area_m2']:,.1f} m²" if plan.get("area_m2") is not None else "N/A"
    bbox_disp = (
        f"{plan['bbox_width_m']:,.1f} m x {plan['bbox_height_m']:,.1f} m"
        if plan.get("bbox_width_m") is not None and plan.get("bbox_height_m") is not None
        else "N/A"
    )
    confirmed_rec_pre = (st.session_state.get("planting_records") or {}).get(plan["field_id"])
    plan_pid = (confirmed_rec_pre or {}).get("planting_id") or ""
    plan_ctx_sig = (
        f"plan|{plan.get('field_id')}|{plan.get('sowing_date')}|{plan.get('decision_date')}|"
        f"{target_season}|{plan.get('irrigation')}|{plan.get('source_mode')}|{json.dumps(plan.get('varieties') or {}, sort_keys=True)}|{plan_pid}"
    )

    col_plan_main, col_plan_assist = st.columns([3, 2], gap="large")
    with col_plan_main:
        st.markdown(
            f"**Intended sowing date:** `{plan['sowing_date']}` · "
            f"**Season:** `{plan['target_season'].title()}` · "
            f"**Irrigation:** `{plan['irrigation'].replace('_', ' ').title()}` · "
            f"**District:** `{plan['district']}` ({plan.get('region', 'Maharashtra')}) · "
            f"**Field:** `{plan['readable_field_label']}` ({area_disp})"
        )

        if plan.get("next_question"):
            st.warning(f"❓ **Question that could change the decision:** {plan['next_question']}")

        expl = plan.get("explanation") or {}
        if language == "en" and expl.get("explanation_markdown"):
            with st.container(border=True):
                st.markdown(expl["explanation_markdown"])
                mode_lbl = expl.get("explanation_mode", "langchain-template-fallback")
                val_lbl = "Validated" if expl.get("validation_passed") else "Validation fallback"
                st.caption(
                    f"Explanation path: `{mode_lbl}` · Pipeline: `{expl.get('langchain_pipeline', 'ChatPromptTemplate | RunnableLambda')}` · "
                    f"Check: `{val_lbl}`"
                )
                if expl.get("fallback_reason") and mode_lbl == "langchain-template-fallback":
                    st.caption(f"Fallback reason: {expl['fallback_reason']}")

        _render_trace_and_coverage(plan)

        for c in plan["candidates"]:
            src_summary = "; ".join(
                f"{s['publisher']} ({s['section']})" + (" [if variety matches]" if s.get("is_conditional_narrower") else "")
                for s in c["sources"]
            )
            with st.container(border=True):
                st.markdown(
                    f"#### {html.escape(c['crop'])} &nbsp; {_badge_html(c['status'])}",
                    unsafe_allow_html=True,
                )
                st.markdown(f"**Deciding condition:** {c['deciding_condition']}")
                st.markdown(f"**Source:** {src_summary}")
                if c.get("selected_variety") and c["selected_variety"] != "Unknown":
                    st.caption(f"Variety evaluated: **{c['selected_variety']}**")
                if c.get("missing_info") and not str(c["missing_info"]).startswith("None"):
                    st.caption(f"Missing or caution: {c['missing_info']}")

                why = c["why_this_result"]
                with st.expander(tr("Why this result? — {crop} ({status})").format(crop=tr(c["crop"]), status=tr(c["status"]))):
                    st.write(
                        f"**Field:** `{why['field_id']}` · **Area:** `{area_disp}` (`{m2_disp}`) · "
                        f"**Bounding box:** `{bbox_disp}` · "
                        f"**Intended sowing date:** `{why['sowing_date']}` · "
                        f"**Decision date:** `{why['decision_date']}` · "
                        f"**Irrigation:** `{why['irrigation_assumption']}` · "
                        f"**Variety:** `{why['variety_assumption']}`"
                    )
                    st.write(f"**Decision:** {why['deciding_condition']}")
                    st.write(f"**Limitation / Gap:** {why['limitation']}")
                    st.write(f"**Variety guidance:** {why['variety_guidance']}")
                    for w in why["applicable_windows"]:
                        cond_tag = " *(conditional variety scope)*" if w.get("is_conditional_narrower") else ""
                        st.markdown(
                            f"- **{w['window_label']}**{cond_tag} — [{w['publisher']} — {w['title']}]({w['url']}) "
                            f"({w['geographic_scope']}, {w['section']}, pub: `{w['publication_date']}`)"
                        )

    with col_plan_assist:
        _render_field_assistant_panel(
            workflow="Plan a crop",
            context_sig=plan_ctx_sig,
            field_id=plan.get("field_id"),
            active_plan=plan,
            polygon_geojson=plan_poly,
            active_result=None,
            saved_assessment=None,
            planting_record=confirmed_rec_pre,
            widget_prefix="plan",
        )

    # Plan Report Downloads
    fitting = [c for c in plan["candidates"] if c["status"] == "Fits the documented sowing window"]
    if fitting and st.checkbox(tr("Show mandi price context"), key="planner_market"):
        from utils.market import market_context
        for candidate in fitting:
            market = st.cache_data(ttl=1800, show_spinner=False)(market_context)(candidate["crop_key"])
            st.caption(f"{candidate['crop']} · {market['source']} · {market['note']}")
            if market["rows"]:
                quotes = pd.DataFrame(market["rows"])
                st.dataframe(quotes, hide_index=True)
                for group, series in quotes.groupby(["market", "variety", "grade"]):
                    if series["date"].nunique() > 1:
                        st.caption(" / ".join(group))
                        st.line_chart(series.set_index("date")["INR/quintal"])
    plan_md = build_planning_report_markdown(plan)
    fid_slug = str(plan.get("field_id", "none")).lower()
    var_sig = "-".join(plan["varieties"][k][:6] for k in sorted(plan["varieties"]))
    dl_suffix = f"{fid_slug}_{plan['sowing_date']}_{plan['decision_date']}_{plan['irrigation']}_{plan['source_mode']}_{var_sig}"
    with st.expander(tr("Export pre-sowing plan (PDF / Markdown / JSON)"), expanded=False):
        st.markdown(plan_md)
        col_p1, col_p2, col_p3 = st.columns(3)
        with col_p1:
            try:
                plan_pdf = build_pdf(
                    plan_md,
                    {
                        "district": f"{plan.get('district', '-')} ({plan.get('field_id', '-')})",
                        "season": f"{plan.get('target_season', '-').title()} (Pre-Sowing Plan)",
                        "crop_type": f"{target_season.title()} pre-sowing plan",
                        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    },
                )
                st.download_button(
                    tr("⬇️ Download Pre-Sowing Plan (PDF)"),
                    data=plan_pdf,
                    file_name=f"presowing_plan_{fid_slug}.pdf",
                    mime="application/pdf",
                    key=f"plan_pdf_{dl_suffix}",
                    use_container_width=True,
                )
            except Exception as e:
                st.warning(f"Couldn't generate PDF ({e}).")
        with col_p2:
            st.download_button(
                tr("⬇️ Download Plan (Markdown)"),
                data=plan_md,
                file_name=f"presowing_plan_{fid_slug}.md",
                mime="text/markdown",
                key=f"plan_md_{dl_suffix}",
                use_container_width=True,
            )
        with col_p3:
            st.download_button(
                tr("⬇️ Download Plan (JSON)"),
                data=json.dumps({"plan_type": "pre_sowing_plan", **plan}, indent=2),
                file_name=f"presowing_plan_{fid_slug}.json",
                mime="application/json",
                key=f"plan_json_{dl_suffix}",
                use_container_width=True,
            )

    # Step 4: Natural Farmer Action Sequence -> Record what I sowed -> Save field for later -> Monitor this field
    st.subheader(tr("4. Record, Save, and Monitor Your Planting"))
    with st.expander(tr("📝 Record what I sowed"), expanded=True):
        st.caption(SESSION_LIFETIME_NOTICE)
        planting_options = PLANTING_CROP_OPTIONS
        if target_season == "kharif":
            planting_options = [c["crop"] for c in plan["candidates"]] + ["Other crop"]
        act_crop_choice = st.selectbox(
            tr("Actual crop planted"),
            ["Select actual crop planted...", *planting_options], format_func=tr,
            index=0,
            key=f"act_crop_{fid_slug}",
        )
        act_crop_custom = ""
        if act_crop_choice == "Other crop":
            act_crop_custom = st.text_input(
                tr("Actual crop name"),
                value="",
                key=f"act_crop_other_{fid_slug}",
                placeholder="e.g., Maize, Onion, Sunflower",
            )
        col_rec1, col_rec2 = st.columns(2)
        with col_rec1:
            act_var_text = st.text_input(
                tr("Actual variety planted (optional)"),
                value="",
                key=f"act_var_{fid_slug}",
                placeholder="e.g., Chickpea-Vikas, M-35-1",
            )
        with col_rec2:
            act_sow_date = st.date_input(
                tr("Actual sowing date"),
                value=None,
                key=f"act_sow_date_{fid_slug}",
                help="Record the actual field sowing date (never auto-filled from planned date).",
            )
        if st.button(tr("Confirm planting record"), key=f"confirm_planting_{fid_slug}"):
            chosen_actual_crop = (
                act_crop_custom.strip()
                if act_crop_choice == "Other crop"
                else ("" if act_crop_choice == "Select actual crop planted..." else act_crop_choice)
            )
            try:
                rec = build_planting_record(
                    plan,
                    plan_poly,
                    actual_crop=chosen_actual_crop,
                    actual_sowing_date=act_sow_date,
                    actual_variety=act_var_text,
                    current_date=get_app_current_date(),
                )
                st.session_state.setdefault("planting_records", {})[plan["field_id"]] = rec
                st.session_state.pop(f"_save_notice_{fid_slug}", None)
                st.success(
                    f"Confirmed planting record for `{plan['field_id']}`: "
                    f"**{rec['actual_crop']}** (Sown on `{rec['actual_sowing_date']}`)."
                )
            except ValueError as exc:
                st.error(str(exc))

    confirmed_rec = (st.session_state.get("planting_records") or {}).get(plan["field_id"])
    if confirmed_rec:
        var_disp = confirmed_rec.get("actual_variety") or "Not specified"
        planned_sow = confirmed_rec["planned_context"].get("planned_sowing_date")
        expected_pid = compute_planting_id(
            confirmed_rec["field_id"],
            confirmed_rec["actual_crop"],
            confirmed_rec["actual_sowing_date"],
            confirmed_rec.get("actual_variety"),
        )
        ws_matches = (
            [r for r in list_saved_plantings(active_ws) if r.get("planting_id") == expected_pid]
            if active_ws
            else []
        )
        saved_rec_match = ws_matches[0] if ws_matches else None
        display_rec = saved_rec_match or confirmed_rec

        with st.container(border=True):
            st.success(
                f"Farmer-reported planting confirmed (`{confirmed_rec['field_id']}`): "
                f"**{confirmed_rec['actual_crop']}** (Variety: {var_disp}) · "
                f"**Sown on:** `{confirmed_rec['actual_sowing_date']}` "
                f"*(Planned date `{planned_sow}` kept separate)*"
            )
            if saved_rec_match:
                st.info(
                    f"💾 **Saved in private workspace:** Field Name **{saved_rec_match.get('field_name')}** "
                    f"(`{saved_rec_match.get('planting_id')}`). Reopen from **My fields** later."
                )
            else:
                st.caption(
                    "⏳ **Session-only record:** Closing this browser clears unsaved plantings unless saved below."
                )

            if st.session_state.get(f"_save_notice_{fid_slug}"):
                st.success(st.session_state[f"_save_notice_{fid_slug}"])

            st.markdown("##### 💾 Save field for later")
            st.caption(
                "To reopen saved records after closing the browser, open **My fields** and enter your "
                "workspace key. **Anyone who has your workspace key "
                "can open and edit all records in that workspace — keep it private.** Keys are never shown on ordinary cards or report downloads."
            )
            short_name_key = f"save_field_name_{fid_slug}"
            ws_save_key = f"save_ws_key_{fid_slug}"
            if active_ws and not st.session_state.get(ws_save_key):
                st.session_state[ws_save_key] = active_ws

            c_inp1, c_inp2 = st.columns(2)
            with c_inp1:
                entered_short_name = st.text_input(
                    tr("Short field name"),
                    value="",
                    key=short_name_key,
                    placeholder="e.g., Field A - Baramati Chickpea",
                )
            with c_inp2:
                entered_ws_key = st.text_input(
                    tr("Private workspace key (auto-generated if blank)"),
                    key=ws_save_key,
                    type="password",
                    placeholder="e.g., ws-... or custom key",
                )
            if active_ws:
                with st.expander(tr("Show private workspace key"), expanded=False):
                    st.caption("Keep this private — anyone with this key can access saved fields in this workspace.")
                    st.code(active_ws, language=None)
            c_sv1, c_sv2, c_sv3 = st.columns(3)
            with c_sv1:
                if st.button(tr("💾 Save field for later"), key=f"save_field_btn_{fid_slug}", use_container_width=True):
                    chosen_ws = normalize_workspace_key(entered_ws_key or active_ws)
                    if entered_ws_key and not chosen_ws:
                        st.error("Invalid workspace key. Check the key before saving.")
                        return
                    if active_ws and chosen_ws != active_ws:
                        st.error("Close the current workspace in My fields before switching keys.")
                        return
                    chosen_ws = chosen_ws or generate_private_workspace_key()
                    try:
                        saved_obj, save_action = save_planting_to_workspace(
                            chosen_ws,
                            confirmed_rec,
                            field_name=entered_short_name,
                        )
                        st.session_state.setdefault("planting_records", {})[plan["field_id"]] = saved_obj
                        _select_workspace(chosen_ws)
                        action_note = (
                            "Saved new planting record"
                            if save_action == "created"
                            else "Updated existing planting record without duplicating"
                        )
                        st.session_state[f"_save_notice_{fid_slug}"] = (
                            f"{action_note}: **{saved_obj.get('field_name')}** (`{saved_obj.get('planting_id')}`). "
                            "Reopen anytime via **My fields** (expand 'Show private workspace key' above to copy your key)."
                        )
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
            with c_sv2:
                st.button(
                    tr("🔑 New private workspace key"),
                    disabled=bool(active_ws),
                    key=f"new_ws_btn_{fid_slug}",
                    on_click=_create_new_workspace,
                    args=(ws_save_key,),
                    use_container_width=True,
                )
            with c_sv3:
                st.download_button(
                    tr("⬇️ Export Field JSON"),
                    data=serialize_planting_export(display_rec),
                    file_name=f"saved_field_{fid_slug}.json",
                    mime="application/json",
                    key=f"plan_export_field_json_{fid_slug}",
                    use_container_width=True,
                )

            st.divider()
            st.button(
                tr("🛰️ Monitor this field"),
                type="primary",
                key=f"monitor_field_{fid_slug}",
                on_click=_activate_monitoring_handoff,
                args=(plan, plan_poly, display_rec, aoi_mode, preset_name),
                use_container_width=True,
            )
