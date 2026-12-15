from ui.language import tr
import streamlit as st
from utils.alerts import list_alerts
from utils.i18n import alert_text
from ui.language import listen
from ui.session import (
    _activate_monitoring_handoff,
    _clear_assistant_state,
    _load_saved_into_planner,
)
from utils.field_store import (
    compute_planting_id,
    delete_saved_planting,
    list_saved_plantings,
    list_workspace_assessments,
    parse_imported_planting,
    save_planting_to_workspace,
    serialize_planting_export,
)
from utils.geo import canonical_field_id, format_area_ha
from utils.planting import get_app_current_date, validate_saved_planting_consistency


def _render_my_fields_view(active_ws: str) -> None:
    st.subheader(tr("Saved Plantings & Assessments"))
    with st.expander(tr("Field alert inbox")):
        inbox = list_alerts(active_ws)
        if not inbox:
            st.caption("No alerts in this workspace.")
        for entry in inbox:
            st.caption(entry["planting"])
            language = st.session_state.get("language", "en")
            message = alert_text(entry["message"], language)
            st.write(message)
            listen(message, f"speech-{entry['planting']}-{entry['day']}", language)

    ws_records = list_saved_plantings(active_ws) if active_ws else []
    imported_records = st.session_state.get("imported_saved_fields") or []
    seen_pids = {r.get("planting_id") for r in ws_records if r.get("planting_id")}
    mf_records = list(ws_records) + [
        r for r in imported_records if r.get("planting_id") not in seen_pids
    ]

    with st.expander(tr("📥 Import portable field JSON file"), expanded=not bool(mf_records)):
        uploaded_field_file = st.file_uploader(
            tr("Upload saved field JSON (.json)"),
            type=["json"],
            key="mf_import_json_uploader",
        )
        if st.button(tr("Import field package"), key="mf_import_btn"):
            if uploaded_field_file is None:
                st.warning("Select a saved field `.json` file first.")
            else:
                try:
                    raw_txt = uploaded_field_file.getvalue().decode("utf-8")
                    imported_rec = parse_imported_planting(raw_txt)
                    if active_ws:
                        saved_imp, imp_action = save_planting_to_workspace(
                            active_ws,
                            imported_rec,
                            field_name=imported_rec.get("field_name"),
                        )
                        st.success(
                            f"Imported **{saved_imp.get('field_name')}** (`{saved_imp['planting_id']}`) into "
                            f"your active private workspace ({imp_action})."
                        )
                    else:
                        existing_imp = list(st.session_state.get("imported_saved_fields") or [])
                        existing_imp = [
                            r for r in existing_imp if r.get("planting_id") != imported_rec.get("planting_id")
                        ]
                        existing_imp.append(imported_rec)
                        st.session_state["imported_saved_fields"] = existing_imp
                        st.success(
                            f"Imported **{imported_rec.get('field_name') or imported_rec['field_id']}** into this session. "
                            "Open or create a workspace key above if you want to save it on disk."
                        )
                    st.rerun()
                except ValueError as exc:
                    st.error(f"Could not import field package: {exc}")

    if not mf_records:
        if active_ws:
            st.info(
                "No saved plantings in this workspace yet. Switch to **Plan a crop**, confirm what you sowed, "
                "and click **Save field for later** to keep a field here."
            )
        else:
            st.info(
                "No saved fields loaded yet. Enter a private workspace key above, import a field `.json` file, "
                "or start in **Plan a crop** to save your first field."
            )
        return

    ws_assessments_all = list_workspace_assessments(active_ws) if active_ws else []

    # Group plantings by canonical field_id so two seasons on one parcel stay clearly paired
    grouped_by_field: dict[str, list[dict]] = {}
    for rec in mf_records:
        fid = rec.get("field_id") or "FLD-UNKNOWN"
        grouped_by_field.setdefault(fid, []).append(rec)

    for fid, grp_records in grouped_by_field.items():
        grp_records.sort(key=lambda r: (str(r.get("actual_sowing_date") or ""), str(r.get("updated_at") or "")), reverse=True)
        head_rec = grp_records[0]
        area_disp = format_area_ha(head_rec.get("area_ha"))
        dist_disp = head_rec.get("district") or "Maharashtra"
        season_count = len(grp_records)

        with st.container(border=True):
            st.markdown(
                f"### 🌾 Field Parcel `{fid}` — {dist_disp} · {area_disp} · "
                f"{season_count} saved planting{'s' if season_count != 1 else ''}"
            )
            for idx, rec in enumerate(grp_records):
                pid = rec.get("planting_id") or f"session-{fid}-{idx}"
                fname = rec.get("field_name") or fid
                var_disp = rec.get("actual_variety") or "Not specified"
                rec_assess = [a for a in ws_assessments_all if a.get("planting_id") == rec.get("planting_id")]

                with st.container(border=True):
                    st.markdown(f"#### 🌱 {fname}")
                    st.markdown(
                        f"**Crop:** {rec.get('actual_crop')} (Variety: {var_disp}) · "
                        f"**Sown on:** `{rec.get('actual_sowing_date')}` · "
                        f"**Planting ID:** `{pid}`"
                    )
                    planned_sow = (rec.get("planned_context") or {}).get("planned_sowing_date")
                    if planned_sow and planned_sow != rec.get("actual_sowing_date"):
                        st.caption(f"Original planned sowing date kept separate: `{planned_sow}`")

                    rec_consistency = validate_saved_planting_consistency(rec)
                    if not rec_consistency["is_consistent"]:
                        st.warning(rec_consistency["warning_message"], icon="⚠️")
                        with st.expander(tr("Correct inconsistent actual sowing date"), expanded=True):
                            corr_date = st.date_input(
                                tr("Corrected actual sowing date"),
                                value=None,
                                key=f"mf_fix_date_{pid}_{idx}",
                                help=f"Enter the actual sowing date on or before {get_app_current_date().isoformat()}.",
                            )
                            if st.button(tr("Save corrected sowing date"), key=f"mf_fix_btn_{pid}_{idx}"):
                                app_today = get_app_current_date()
                                if corr_date is None:
                                    st.error("Choose a valid corrected sowing date first.")
                                elif corr_date > app_today:
                                    st.error(
                                        f"Actual sowing date (`{corr_date.isoformat()}`) cannot be after `{app_today.isoformat()}`."
                                    )
                                else:
                                    fixed_payload = {
                                        **rec,
                                        "actual_sowing_date": corr_date.isoformat(),
                                    }
                                    if rec.get("storage_scope") == "private_local_workspace" and active_ws:
                                        saved_fixed, _ = save_planting_to_workspace(
                                            active_ws,
                                            fixed_payload,
                                            field_name=rec.get("field_name"),
                                        )
                                        if saved_fixed.get("planting_id") != rec.get("planting_id") and rec.get("planting_id"):
                                            delete_saved_planting(active_ws, rec["planting_id"])
                                    else:
                                        new_pid = compute_planting_id(
                                            rec.get("field_id") or canonical_field_id(rec.get("polygon_geojson")),
                                            str(rec.get("actual_crop") or ""),
                                            corr_date.isoformat(),
                                            rec.get("actual_variety"),
                                        )
                                        fixed_payload["planting_id"] = new_pid
                                        cur_imp = list(st.session_state.get("imported_saved_fields") or [])
                                        cur_imp = [item for item in cur_imp if item.get("planting_id") != rec.get("planting_id")]
                                        cur_imp.append(fixed_payload)
                                        st.session_state["imported_saved_fields"] = cur_imp
                                    active_mon = st.session_state.get("active_monitoring_field") or {}
                                    if (active_mon.get("planting_record") or {}).get("planting_id") == rec.get("planting_id"):
                                        st.session_state.pop("active_monitoring_field", None)
                                        _clear_assistant_state()
                                    st.rerun()

                    if rec_assess:
                        latest_a = rec_assess[-1]
                        a_primary = latest_a.get("primary_acquisition_date") or "Unavailable"
                        a_latest = latest_a.get("latest_real_observed_acquisition_date")
                        a_passed = bool(latest_a.get("latest_real_passed_quality_checks"))
                        a_latest_lbl = "Latest clear observation retrieved" if (a_latest and a_passed) else "Latest real observation retrieved"
                        a_ndvi = f"{float(latest_a['mean_ndvi']):.3f}" if latest_a.get("mean_ndvi") is not None else "N/A"
                        a_mode = "Live Satellite" if latest_a.get("execution_mode") == "live" else str(latest_a.get("execution_mode") or "mock")
                        st.info(
                            f"**Most recent saved assessment:** {latest_a.get('diagnosis') or '-'} "
                            f"({latest_a.get('risk_level') or 'N/A'} risk · NDVI {a_ndvi} · `{a_mode}`)  \n"
                            f"**Image used for this assessment:** `{a_primary}` · "
                            f"**{a_latest_lbl}:** `{a_latest or 'Unavailable'}`",
                            icon="🛰️",
                        )
                    else:
                        st.caption("No saved imagery assessment yet for this planting — click **Monitor this field** below.")

                    c_act1, c_act2, c_act3 = st.columns(3)
                    with c_act1:
                        st.button(
                            tr("🛰️ Monitor this field"),
                            type="primary",
                            key=f"mf_monitor_{pid}_{idx}",
                            on_click=_activate_monitoring_handoff,
                            args=(None, rec.get("polygon_geojson"), rec, "Manual map drawing", None),
                            use_container_width=True,
                        )
                    with c_act2:
                        st.button(
                            tr("🌱 Open in Planner"),
                            key=f"mf_planner_{pid}_{idx}",
                            on_click=_load_saved_into_planner,
                            args=(rec,),
                            use_container_width=True,
                        )
                    with c_act3:
                        st.download_button(
                            tr("⬇️ Export Field JSON"),
                            data=serialize_planting_export(rec),
                            file_name=f"saved_field_{str(fid).lower()}_{str(pid).lower()}.json",
                            mime="application/json",
                            key=f"mf_export_{pid}_{idx}",
                            use_container_width=True,
                        )

                    # Keep removal visually separated from opening / exporting
                    if st.button(tr("Create shareable field report"), key=f"share-{pid}",
                                 help=("In shared mode the QR link requires the same account. In local mode "
                                       "anyone with the link and access to this app can view the snapshot.")):
                        import os
                        from utils.shared_records import share_record
                        from utils.pdfexport import farmer_pdf
                        url = share_record(rec, os.getenv("AGRISENSE_PUBLIC_URL") or st.context.url)
                        report = farmer_pdf(rec, rec_assess[-1] if rec_assess else None, url,
                                            st.session_state.get("language", "en"))
                        st.download_button(tr("Field report"), report, f"{pid}.pdf", "application/pdf",
                                           key=f"pdf-{pid}", on_click="ignore")
                    with st.expander(tr("Manage / remove this saved planting"), expanded=False):
                        st.caption("Removing a planting deletes it from your saved list and cannot be undone without a backup JSON.")
                        if st.button(tr("🗑️ Remove this planting"), key=f"mf_remove_{pid}_{idx}"):
                            if rec.get("storage_scope") == "private_local_workspace" and active_ws and rec.get("planting_id"):
                                delete_saved_planting(active_ws, rec["planting_id"])
                            else:
                                cur_imp = st.session_state.get("imported_saved_fields") or []
                                st.session_state["imported_saved_fields"] = [
                                    item for item in cur_imp if item.get("planting_id") != rec.get("planting_id")
                                ]
                            st.rerun()

    if active_ws:
        st.divider()
        st.subheader(tr("Saved Imagery Assessments"))
        if not ws_assessments_all:
            st.caption("No imagery assessments have been saved in this workspace yet.")
        else:
            for a in reversed(ws_assessments_all):
                a_latest = a.get("latest_real_observed_acquisition_date")
                a_passed = bool(a.get("latest_real_passed_quality_checks"))
                a_lbl = "Latest clear observation retrieved" if (a_latest and a_passed) else "Latest real observation retrieved"
                st.caption(
                    f"• `{a.get('assessment_id')}` · **{a.get('field_name') or a.get('field_id')}** (`{a.get('planting_id') or '-'}`) · "
                    f"Sown on: `{a.get('actual_sowing_date') or '-'}` · "
                    f"Image used for this assessment: `{a.get('primary_acquisition_date') or 'Unavailable'}` (`{a.get('primary_scene_id') or '-'}`) · "
                    f"{a_lbl}: `{a_latest or 'Unavailable'}` · "
                    f"Mode: `{a.get('execution_mode') or '-'}`"
                )
