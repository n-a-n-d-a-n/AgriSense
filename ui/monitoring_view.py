from ui.language import tr
import pandas as pd
import streamlit as st
from agents.graph import run_pipeline
from datetime import date, timedelta
from ui.assistant_panel import _render_field_assistant_panel
from ui.results import _render_area_result
from utils.config import get_sentinel_hub_credentials, is_gemini_mock
from utils.crops import CROP_DISPLAY_NAMES
from utils.dashboard import build_comparison_rows, describe_prerun_imagery_status
from utils.field_store import list_workspace_assessments, save_assessment_to_workspace
from utils.geo import canonical_field_id, validate_polygon
from utils.history import save_run
from utils.planting import (
    extract_run_observation_dates,
    validate_saved_planting_consistency,
)


def _render_monitoring_view(
    active_ws: str,
    aoi_mode: str,
    preset_name: str | None,
    areas_to_run: list,
    validated_handoff: dict | None,
    handoff_error: bool,
    *,
    controls_container=None,
) -> None:
    sh_client_id, sh_client_secret = get_sentinel_hub_credentials()

    has_mon_results = bool(st.session_state.get("last_results"))
    if has_mon_results and controls_container is not None:
        with controls_container:
            source_ctx = st.expander(
                tr("🛰️ Satellite source & dates (click to re-run)"),
                expanded=False,
            )
    elif has_mon_results:
        source_ctx = st.expander(
            tr("🛰️ Satellite source & observation dates (click to change or re-run analysis)"),
            expanded=False,
        )
    else:
        st.subheader(tr("2. Satellite Source & Observation Dates"))
        source_ctx = st.container(border=True)

    with source_ctx:
        provider_options = [
            "AWS Earth Search (Public Open Data / Live Sentinel-2 COGs)",
            "Synthetic Raster (Mock Mode)",
        ]
        if sh_client_id and sh_client_secret:
            provider_options.append("Sentinel Hub Process API (OAuth Live)")

        col_m1, col_m2, col_m3 = st.columns([2, 1, 1])
        with col_m1:
            import os
            if os.getenv("AGRISENSE_CROP_CLASSIFIER") == "random_forest":
                st.caption("Optional RandomForest. The bundled training example uses synthetic phenology; its accuracy is not field validation. Missing models use curve matching.")
            selected_provider_label = st.selectbox(
                tr("Imagery Provider"),
                provider_options, format_func=tr,
                index=0,
            )
        if "AWS Earth Search" in selected_provider_label:
            chosen_provider = "earth_search"
            force_mock_choice = False
        elif "Sentinel Hub" in selected_provider_label:
            chosen_provider = "sentinel_hub"
            force_mock_choice = False
        else:
            chosen_provider = "earth_search"
            force_mock_choice = True

        default_end = st.session_state.get(
            "calibrated_end",
            date(2023, 10, 30) if chosen_provider == "earth_search" and not force_mock_choice else date.today() - timedelta(days=3),
        )
        default_start = st.session_state.get(
            "calibrated_start",
            date(2023, 10, 1) if chosen_provider == "earth_search" and not force_mock_choice else default_end - timedelta(days=14),
        )
        with col_m2:
            start_date = st.date_input(tr("Start date"), value=default_start, key="mon_start_date")
        with col_m3:
            end_date = st.date_input(tr("End date"), value=default_end, key="mon_end_date")

        enable_seasonal = False
        if chosen_provider == "earth_search" and not force_mock_choice:
            col_q1, col_q2 = st.columns([2, 1])
            with col_q1:
                enable_seasonal = st.checkbox(
                    tr("Track multi-date seasonal observations (AWS Earth Search catalog)"),
                    value=True,
                )
            with col_q2:
                if st.button(tr("Oct 2023 Post-Monsoon window"), use_container_width=True):
                    st.session_state["calibrated_start"] = date(2023, 10, 1)
                    st.session_state["calibrated_end"] = date(2023, 10, 30)
                    st.rerun()

        prerun_imagery = describe_prerun_imagery_status(
            chosen_provider=chosen_provider,
            force_mock=force_mock_choice,
            has_sentinel_hub_creds=bool(sh_client_id and sh_client_secret),
        )
        st.caption(
            f"{prerun_imagery['message']} · Report format: "
            f"{'Live AI summary' if not is_gemini_mock() else 'Structured scientific template'}"
        )

        if validated_handoff:
            run_label = tr("Run analysis on confirmed field ({field})").format(field=validated_handoff["field_id"])
        elif aoi_mode == "Quick regional preset":
            run_label = tr("Run analysis on {preset} preset").format(preset=preset_name)
        else:
            run_label = "Run analysis on drawn area(s)"
        run_button = st.button(tr(run_label), type="primary")

    if validated_handoff and validated_handoff.get("planting_record"):
        handoff_check = validate_saved_planting_consistency(validated_handoff["planting_record"])
        if not handoff_check["is_consistent"]:
            st.warning(handoff_check["warning_message"], icon="⚠️")

    if not areas_to_run and not run_button:
        st.info(
            "No field selected yet. Draw a field polygon above, select a **Quick regional preset**, "
            "or reopen a saved field from **My fields**."
        )
        return

    if run_button:
        if handoff_error:
            st.error("Carried field record is incomplete. Clear the selected field or confirm a valid planting first.")
        elif not areas_to_run:
            st.error("Select a preset or draw at least one parcel boundary on the map first.")
        else:
            validation_errors = []
            for label, poly in areas_to_run:
                is_valid, err_msg = validate_polygon(poly)
                if not is_valid:
                    validation_errors.append(f"**{label}**: {err_msg}")
            if validation_errors:
                for err in validation_errors:
                    st.error(err)
            else:
                results = []
                with st.spinner(f"Analyzing {len(areas_to_run)} parcel(s) across Geo → Input → Crop → Vision → Reasoning → Report..."):
                    for label, poly in areas_to_run:
                        poly_fid = canonical_field_id(poly)
                        planting_for_poly = (
                            validated_handoff["planting_record"]
                            if validated_handoff and validated_handoff.get("field_id") == poly_fid
                            else None
                        )
                        result = run_pipeline(
                            poly,
                            start_date,
                            end_date,
                            imagery_provider=chosen_provider,
                            force_mock=force_mock_choice,
                            fetch_seasonal_series=enable_seasonal,
                            max_seasonal_scenes=4,
                            field_id=poly_fid,
                            planting_record=planting_for_poly,
                        )
                        results.append((label, result))
                        if not result.get("error"):
                            obs_dates = extract_run_observation_dates(result)
                            save_run({
                                "label": label,
                                "field_id": poly_fid,
                                "planting_id": (planting_for_poly or {}).get("planting_id"),
                                "field_name": (planting_for_poly or {}).get("field_name"),
                                "has_planting_record": bool(planting_for_poly),
                                "diagnosis": result["diagnosis"],
                                "risk_level": result["risk_level"],
                                "crop_type": result.get("crop_type"),
                                "crop_confidence": result.get("crop_confidence"),
                                "district": result.get("district"),
                                "season": result.get("season"),
                                "execution_mode": result.get("provenance", {}).get("execution_mode", "mock"),
                                "is_synthetic": result.get("provenance", {}).get("is_synthetic_imagery", True),
                                "scene_id": result.get("provenance", {}).get("scene_id"),
                                "primary_acquisition_date": obs_dates.get("primary_acquisition_date"),
                                "latest_real_observed_acquisition_date": obs_dates.get("latest_real_observed_acquisition_date"),
                                "report_source": result.get("provenance", {}).get("report_source"),
                                "validation_status": result.get("report_validation", {}).get("status"),
                            })
                            if active_ws:
                                save_assessment_to_workspace(
                                    active_ws,
                                    result,
                                    field_name=(planting_for_poly or {}).get("field_name"),
                                )
                st.session_state["last_results"] = results
                st.session_state["_last_results_fids"] = tuple(canonical_field_id(p) for _, p in areas_to_run)
                st.rerun()

    lp = st.session_state.get("last_plan")
    lp_poly = st.session_state.get("last_plan_polygon")

    def _plan_for_field(target_fid: str | None) -> dict | None:
        if not target_fid or not isinstance(lp, dict) or lp.get("field_id") != target_fid:
            return None
        if lp_poly and not lp.get("polygon_geojson"):
            return {**lp, "polygon_geojson": lp_poly}
        return lp

    def _saved_assessment_for_field(target_fid: str | None, target_pid: str | None) -> dict | None:
        if not active_ws or not target_fid:
            return None
        if target_pid:
            by_pid = list_workspace_assessments(active_ws, planting_id=target_pid)
            if by_pid:
                return by_pid[-1]
        by_fid = list_workspace_assessments(active_ws, field_id=target_fid)
        return by_fid[-1] if by_fid else None

    if "last_results" in st.session_state:
        results = st.session_state["last_results"]
        if len(results) > 1:
            st.subheader(tr("Compare selected parcels"))
            rows = build_comparison_rows(results, CROP_DISPLAY_NAMES)
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            st.divider()

        if len(results) == 1:
            r0 = results[0][1]
            r0_fid = r0.get("field_id") or (r0.get("provenance") or {}).get("aoi", {}).get("field_id") or canonical_field_id(r0.get("polygon_geojson"))
            r0_pid = (r0.get("planting_record") or {}).get("planting_id")
            _render_area_result(
                results[0][0],
                r0,
                0,
                active_plan_for_field=_plan_for_field(r0_fid),
                saved_assessment_for_field=_saved_assessment_for_field(r0_fid, r0_pid),
            )
        else:
            tabs = st.tabs([label for label, _ in results])
            for i, (tab, (label, result)) in enumerate(zip(tabs, results)):
                with tab:
                    ri_fid = result.get("field_id") or (result.get("provenance") or {}).get("aoi", {}).get("field_id") or canonical_field_id(result.get("polygon_geojson"))
                    ri_pid = (result.get("planting_record") or {}).get("planting_id")
                    _render_area_result(
                        label,
                        result,
                        i,
                        active_plan_for_field=_plan_for_field(ri_fid),
                        saved_assessment_for_field=_saved_assessment_for_field(ri_fid, ri_pid),
                    )
    elif validated_handoff or areas_to_run:
        active_lbl_m, active_poly_m = areas_to_run[-1] if aoi_mode == "Manual map drawing" else areas_to_run[0]
        cur_fid_m = canonical_field_id(active_poly_m)
        cur_prec_m = (
            validated_handoff.get("planting_record")
            if validated_handoff and validated_handoff.get("field_id") == cur_fid_m
            else None
        )
        cur_pid_m = (cur_prec_m or {}).get("planting_id")
        latest_saved_m = _saved_assessment_for_field(cur_fid_m, cur_pid_m)
        wait_sig = f"mon_wait|{cur_fid_m}|{cur_pid_m or ''}|{(latest_saved_m or {}).get('assessment_id') or ''}"

        col_mw_left, col_mw_assist = st.columns([3, 2], gap="large")
        with col_mw_left:
            with st.container(border=True):
                st.markdown(f"#### Selected parcel: `{cur_fid_m}`")
                if cur_prec_m:
                    st.markdown(
                        f"**Farmer-reported planting:** {cur_prec_m.get('actual_crop')} "
                        f"(Variety: {cur_prec_m.get('actual_variety') or 'Not specified'}) · "
                        f"**Sown on:** `{cur_prec_m.get('actual_sowing_date')}`"
                    )
                if latest_saved_m:
                    a_ndvi = (
                        f"{float(latest_saved_m['mean_ndvi']):.3f}"
                        if latest_saved_m.get("mean_ndvi") is not None
                        else "Unavailable"
                    )
                    st.info(
                        f"**Latest saved workspace assessment (`{latest_saved_m.get('assessment_id')}`):** "
                        f"NDVI `{a_ndvi}` · Primary image `{latest_saved_m.get('primary_acquisition_date') or 'Unavailable'}` · "
                        f"Scene `{latest_saved_m.get('primary_scene_id') or 'N/A'}` · Mode `{latest_saved_m.get('execution_mode') or '-'}`",
                        icon="🛰️",
                    )
                    st.caption("Click **Run analysis** above to fetch fresh imagery, or ask about the saved assessment on the right.")
                else:
                    st.info("No saved assessment loaded for this field yet. Click **Run analysis** above to fetch satellite or demo observations.")
        with col_mw_assist:
            _render_field_assistant_panel(
                workflow="Monitor a field",
                context_sig=wait_sig,
                field_id=cur_fid_m,
                active_plan=_plan_for_field(cur_fid_m),
                polygon_geojson=active_poly_m,
                active_result=None,
                saved_assessment=latest_saved_m,
                planting_record=cur_prec_m,
                widget_prefix="mon_wait",
            )
