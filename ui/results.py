from ui.language import tr
import html
import json
import numpy as np
import pandas as pd
import streamlit as st
from datetime import datetime
import streamlit_folium
from ui.assistant_panel import _render_field_assistant_panel
from ui.maps import _build_result_map, _to_uint8_rgba
from ui.session import _clear_active_handoff
from ui.theme import _badge_html
from utils.colormap import ndvi_to_rgba
from utils.crops import CROP_DISPLAY_NAMES
from utils.dashboard import format_confidence
from utils.geo import canonical_field_id, format_area_ha
from utils.pdfexport import build_pdf
from utils.planting import build_monitoring_summary, validate_saved_planting_consistency


def _render_area_result(
    label: str,
    result: dict,
    index: int,
    *,
    active_plan_for_field: dict | None = None,
    saved_assessment_for_field: dict | None = None,
) -> None:
    if result.get("error"):
        st.error(f"{label}: {result['error']}")
        return

    prov = result.get("provenance") or {}
    aoi_info = prov.get("aoi") or {}
    summary = result.get("monitoring_summary") or build_monitoring_summary(result)
    t_ctx = result.get("temporal_context")
    p_rec = result.get("planting_record") or {}
    field_id = result.get("field_id") or aoi_info.get("field_id") or canonical_field_id(result.get("polygon_geojson"))
    exec_mode = prov.get("execution_mode", "mock")
    report_source = prov.get("report_source", "mock-template")
    imagery_status = result.get("imagery_status")

    scene_sig = summary.get("primary_scene_id") or prov.get("scene_id") or ""
    p_date_sig = summary.get("primary_acquisition_date") or ""
    pid_sig = p_rec.get("planting_id") or p_rec.get("actual_sowing_date") or ""
    mon_ctx_sig = f"monitor|{field_id}|{pid_sig}|{scene_sig}|{p_date_sig}|{exec_mode}"

    col_mon_left, col_mon_assist = st.columns([3, 2], gap="large")
    with col_mon_left:
        # 1. Compact Header + Inline 1-line Field & Planting Summary Card
        c_hdr, c_clr = st.columns([4, 1.3])
        with c_hdr:
            st.subheader(tr("What did we learn about this field?"))
        with c_clr:
            st.button(
                tr("Clear selected field"),
                key=f"clear_field_res_{index}_{field_id}",
                on_click=_clear_active_handoff,
                use_container_width=True,
            )

        with st.container(border=True):
            area_disp = format_area_ha(aoi_info.get("area_ha", aoi_info.get("area_hectares")))
            fname = p_rec.get("field_name") or field_id
            planting_bit = (
                f"Farmer: {summary.get('farmer_reported_crop')} ({summary.get('farmer_reported_sowing_date')})"
                if summary.get("has_planting_record") and t_ctx
                else "Standalone check (no planting record)"
            )
            st.markdown(
                f"**{fname}** (`{field_id}`) · {area_disp} · "
                f"{result.get('district', 'Unknown')} / {str(result.get('season', 'Unknown')).title()} · {planting_bit}"
            )

        # 1b. Labelled satellite map (immediately below field summary, fits inside 1366x768 at scroll=0)
        st.markdown("#### Labelled satellite map")
        c_bm, c_ov = st.columns([2.0, 2.7])
        with c_bm:
            map_basemap = st.radio(
                tr("Map basemap"),
                ["Satellite (Esri)", "Streets (OSM)"], format_func=tr,
                horizontal=True,
                key=f"res_basemap_{index}_{field_id}",
                label_visibility="collapsed",
            )
        with c_ov:
            overlay_opts = ["NDVI (Vigor)", "None (Basemap only)"]
            if result.get("crop_confidence_map") is not None:
                overlay_opts.insert(1, "Confidence")
            map_overlay = st.radio(
                tr("Assessment overlay"),
                overlay_opts, format_func=tr,
                horizontal=True,
                key=f"res_overlay_{index}_{field_id}",
                label_visibility="collapsed",
            )

        is_synth_map = bool(prov.get("is_synthetic_imagery", exec_mode != "live"))
        ndvi_arr = result.get("ndvi")
        mean_ndvi_val = None
        if ndvi_arr is not None and np.any(np.isfinite(ndvi_arr)):
            mean_ndvi_val = float(np.mean(ndvi_arr[np.isfinite(ndvi_arr)]))
        overlay_arg = "Crop-match confidence" if map_overlay == "Confidence" else map_overlay
        result_map = _build_result_map(
            result["polygon_geojson"],
            ndvi_arr,
            result.get("crop_confidence_map"),
            result.get("crop_type", ""),
            basemap=map_basemap,
            overlay_mode=overlay_arg,
            field_label=p_rec.get("field_name") or label or field_id,
            field_id=field_id,
            area_ha=aoi_info.get("area_ha", aoi_info.get("area_hectares")),
            district=result.get("district"),
            farmer_reported_crop=summary.get("farmer_reported_crop") if summary.get("has_planting_record") else None,
            imagery_source=prov.get("provider") or ("Synthetic Raster (Mock Mode)" if is_synth_map else "Sentinel-2 L2A"),
            primary_acq_date=summary.get("primary_acquisition_date"),
            latest_real_date=summary.get("latest_real_observed_acquisition_date"),
            is_synthetic=is_synth_map,
            imagery_status=result.get("imagery_status"),
            mean_ndvi=mean_ndvi_val,
        )
        from ui.observation_layers import add_observation_layers
        add_observation_layers(result_map, result, f"{index}-{field_id}")
        bm_slug = "sat" if "Satellite" in map_basemap else "osm"
        ov_slug = "ndvi" if "NDVI" in map_overlay else ("conf" if "Conf" in map_overlay else "none")
        streamlit_folium.st_folium(
            result_map,
            height=320,
            use_container_width=True,
            key=f"result_map_{index}_{field_id}_{bm_slug}_{ov_slug}_{summary.get('primary_acquisition_date') or 'na'}",
        )

        # Imagery Source / Quality State Banner directly below the map so imagery sits above fold
        if imagery_status == "insufficient_clear_imagery":
            st.warning(
                result.get(
                    "validation_notes",
                    "Insufficient clear satellite pixels over your selected field; no valid satellite pixel pattern is displayed.",
                ),
                icon="⚠️",
            )
        elif exec_mode == "live":
            tmpl_note = (
                " · Written using structured scientific template (not live AI text)"
                if report_source != "gemini-live"
                else ""
            )
            st.success(
                f"🛰️ **Live Satellite Imagery** ({prov.get('provider', 'Copernicus Sentinel-2 L2A')}){tmpl_note}",
                icon="🟢",
            )
        elif exec_mode == "live_fallback_to_mock":
            st.warning(
                "⚠️ **Live Retrieval Failed — Synthetic Fallback Used:** Showing a synthetic demonstration raster instead of real satellite imagery.",
                icon="⚠️",
            )
        else:
            st.info(
                "🧪 **Synthetic Demonstration Raster (Mock Mode):** Demonstration pixels shown for testing; not real satellite telemetry.",
                icon="🧪",
            )

        if p_rec:
            rec_check = validate_saved_planting_consistency(p_rec)
            if not rec_check["is_consistent"]:
                st.warning(rec_check["warning_message"], icon="⚠️")

        # 2. Main Observation & Three Distinct Dates
        with st.container(border=True):
            diag = result.get("diagnosis", "Unavailable")
            risk = str(result.get("risk_level", "unknown")).title()
            st.markdown(
                f"**Main observation:** {html.escape(str(diag))} &nbsp; {_badge_html(f'{risk} risk')}",
                unsafe_allow_html=True,
            )
            st.write(summary.get("q3_conclusion") or result.get("diagnosis_reasoning") or "")

            primary_d = summary.get("primary_acquisition_date")
            latest_d = summary.get("latest_real_observed_acquisition_date")
            latest_passed = bool(summary.get("latest_real_passed_quality_checks"))
            p_days = t_ctx.get("primary_days_since_sowing") if t_ctx else None
            l_days = t_ctx.get("latest_real_days_since_sowing") if t_ctx else None
            p_days_str = (f" ({p_days:+d} days vs sowing)" if p_days != 0 else " (0 days vs sowing)") if p_days is not None else ""
            l_days_str = (f" ({l_days:+d} days vs sowing)") if (l_days is not None and l_days != 0) else (" (0 days vs sowing)" if l_days == 0 else "")

            sown_disp = summary.get("farmer_reported_sowing_date") if summary.get("has_planting_record") else "Not recorded"
            st.markdown(f"- **Sown on:** `{sown_disp}`")
            st.markdown(f"- **Image used for this assessment:** `{primary_d or 'Unavailable'}`{p_days_str}")

            if latest_d and latest_passed:
                st.markdown(f"- **Latest clear observation retrieved:** `{latest_d}`{l_days_str}")
            elif latest_d and not latest_passed:
                st.markdown(f"- **Latest real observation retrieved:** `{latest_d}`{l_days_str}")
                st.caption(f"Latest observation quality: {summary.get('latest_real_quality_note', 'Clear-pixel check unverified.')}")
            else:
                st.markdown(
                    f"- **Latest real observation retrieved:** Unavailable ({summary.get('latest_real_quality_note', 'Synthetic / no verified real observation')})"
                )

            if primary_d and latest_d and primary_d != latest_d:
                st.info(
                    f"Displayed field measurements (NDVI, NDMI, NDRE, canopy %, and map overlay) come from the "
                    f"**image used for this assessment (`{primary_d}`)**. The newer date (`{latest_d}`) comes from "
                    "the multi-date seasonal observation log.",
                    icon="📅",
                )

    with col_mon_assist:
        _render_field_assistant_panel(
            workflow="Monitor a field",
            context_sig=mon_ctx_sig,
            field_id=field_id,
            active_plan=active_plan_for_field,
            polygon_geojson=result.get("polygon_geojson"),
            active_result=result,
            saved_assessment=saved_assessment_for_field,
            planting_record=p_rec,
            widget_prefix=f"mon_{index}",
        )

    # 3. Measurements from Image Used for This Assessment
    primary_date_note = (
        f"Measured from image used for this assessment ({summary.get('primary_acquisition_date')})"
        if summary.get("primary_acquisition_date")
        else "Satellite spectral measurements"
    )
    st.caption(primary_date_note)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ndvi_arr = result.get("ndvi")
        if ndvi_arr is not None and np.any(np.isfinite(ndvi_arr)):
            st.metric("Mean NDVI (Vigor)", f"{float(np.mean(ndvi_arr[np.isfinite(ndvi_arr)])):.3f}")
        else:
            st.metric("Mean NDVI (Vigor)", "Unavailable")
    with c2:
        ndmi_arr = result.get("ndmi")
        if ndmi_arr is not None and np.any(np.isfinite(ndmi_arr)):
            st.metric("Mean NDMI (Moisture)", f"{float(np.mean(ndmi_arr[np.isfinite(ndmi_arr)])):.3f}")
        else:
            st.metric("Mean NDMI (Moisture)", "Unavailable")
    with c3:
        surface = result.get("surface_fractions", {})
        st.metric("Active Canopy Cover", f"{surface.get('vegetation', 0.0):.1%}")
    with c4:
        st.metric("Valid AOI Coverage", f"{result.get('valid_pixels_pct', 0.0):.1f}%")

    # 4. Seasonal Trajectory
    pheno_prov = result.get("phenology_provenance") or {}
    is_synth_series = bool(pheno_prov.get("is_synthetic_series"))
    ts_vals = result.get("ndvi_timeseries") or []
    ts_labels = result.get("phenology_stage_labels") or []
    st.subheader(tr("Observed canopy trend" if not is_synth_series else "Simulated demonstration curve"))
    if not ts_vals or len(ts_vals) != len(ts_labels):
        st.info("No multi-date satellite trajectory points were retrieved for this run.")
    elif len(ts_vals) == 1 and not is_synth_series:
        st.metric(f"Observed Crop-Canopy NDVI ({ts_labels[0]})", f"{ts_vals[0]:.3f}")
        st.caption("Single clear pass retrieved (no simulated growth stages added).")
    else:
        col_name = "Simulated Curve" if is_synth_series else "Observed Crop-Canopy NDVI"
        df_ts = pd.DataFrame({col_name: ts_vals}, index=ts_labels)
        st.line_chart(df_ts)
        if is_synth_series:
            st.caption("Stages 1–3 are simulated demonstration points.")
        elif pheno_prov.get("provenance_note"):
            st.caption(pheno_prov["provenance_note"])

    # 5. Scientific & Technical Evidence (Collapsed under "View evidence")
    with st.expander(tr("View evidence"), expanded=False):
        crop_key = result.get("crop_type", "uncertain")
        crop_conf = result.get("crop_confidence")
        st.markdown(
            f"- **Primary Scene ID (`Image used for this assessment`):** `{summary.get('primary_scene_id') or 'N/A'}`\n"
            f"- **Latest Real Scene ID:** `{summary.get('latest_real_observed_scene_id') or 'None'}`\n"
            f"- **Provider:** {prov.get('provider', 'Unknown')} · **Execution Mode:** `{exec_mode}` · **Report Source:** `{report_source}`\n"
            f"- **Cloud Cover Estimate:** {result.get('cloud_cover_pct', 0.0):.1f}% · **AOI Valid Pixels:** {result.get('valid_pixels_pct', 0.0):.1f}%\n"
            f"- **Surface Fractions:** Active canopy `{surface.get('vegetation', 0.0):.1%}`, Bare/stubble `{surface.get('bare_surface', 0.0):.1%}`, Water `{surface.get('water_surface', 0.0):.1%}`\n"
            f"- **Satellite Crop Classifier:** `{CROP_DISPLAY_NAMES.get(crop_key, crop_key)}` "
            f"(Score: `{format_confidence(crop_conf) if crop_conf is not None else 'Withheld / Unavailable'}`)"
        )
        if result.get("ndre") is not None and np.any(np.isfinite(result["ndre"])):
            st.caption(f"Mean NDRE (RedEdge): {float(np.mean(result['ndre'][np.isfinite(result['ndre'])])):.3f}")

        st.markdown(
            f"**Three-Question Evidence Breakdown:**\n"
            f"- **1. Farmer report:** {summary['q1_farmer_reported']}\n"
            f"- **2. Satellite evidence:** {summary['q2_satellite_observed']}\n"
            f"- **3. Conclusion scope:** {summary['q3_conclusion']}"
        )

        attempt_hist = result.get("attempt_history") or []
        if attempt_hist:
            st.markdown("**Imagery Selection Attempts**")
            st.dataframe(pd.DataFrame(attempt_hist), use_container_width=True, hide_index=True)

        seasonal_obs = result.get("seasonal_series") or []
        if seasonal_obs:
            st.markdown("**Dated Satellite Observations**")
            obs_rows = [
                {
                    "Acquisition Date": o.get("date"),
                    "Scene ID": o.get("scene_id"),
                    "Scene Cloud %": f"{o.get('cloud_cover_pct', 0.0):.1f}%",
                    "AOI Usable %": f"{float(o.get('usable_pixel_pct', 0.0)):.1f}%",
                    "Mean NDVI": f"{o.get('mean_ndvi'):.3f}" if o.get("mean_ndvi") is not None else "N/A",
                }
                for o in seasonal_obs
            ]
            st.dataframe(pd.DataFrame(obs_rows), use_container_width=True, hide_index=True)

        if result.get("baseline_ndvi") is not None and result.get("ndvi_anomaly") is not None and result.get("ndvi") is not None:
            st.markdown("**Before / After vs. Synthetic 3-Year Baseline**")
            baseline_ndvi_arr = np.clip(result["ndvi"] - result["ndvi_anomaly"], -1, 1)
            b1, b2 = st.columns(2)
            b1.image(_to_uint8_rgba(ndvi_to_rgba(baseline_ndvi_arr)), caption="3-yr baseline", use_container_width=True)
            b2.image(_to_uint8_rgba(ndvi_to_rgba(result["ndvi"])), caption="Current", use_container_width=True)

        matches = result.get("advisory_matches", [])
        if matches:
            st.markdown("**Regional Demonstration Advisories**")
            st.dataframe(pd.DataFrame(matches), use_container_width=True, hide_index=True)

        val_status = result.get("report_validation", {})
        st.caption(
            f"Scientific report safeguard check: {'Passed' if val_status.get('is_valid') else val_status.get('violations')}"
        )

    # 6. Written Report & Downloads (no workspace keys ever exported)
    with st.expander(tr("Full Written Field Report"), expanded=False):
        st.markdown(result["report_markdown"])

    exp_fid_slug = str(field_id or label).replace(" ", "_").lower()
    col_d1, col_d2, col_d3 = st.columns(3)
    with col_d1:
        pdf_bytes = None
        try:
            pdf_bytes = build_pdf(
                result["report_markdown"],
                {
                    "district": f"{result.get('district', '-')} ({field_id})",
                    "season": result.get("season", "-"),
                    "crop_type": CROP_DISPLAY_NAMES.get(result.get("crop_type", ""), "-"),
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                },
            )
        except Exception as e:
            st.warning(f"Couldn't generate PDF ({e}).")
        if pdf_bytes is not None:
            st.download_button(
                tr("⬇️ Download PDF Report"),
                data=pdf_bytes,
                file_name=f"crop_health_report_{exp_fid_slug}.pdf",
                mime="application/pdf",
                key=f"pdf_{index}_{exp_fid_slug}",
                use_container_width=True,
            )

    with col_d2:
        st.download_button(
            tr("⬇️ Download Markdown Report"),
            data=result["report_markdown"],
            file_name=f"crop_health_report_{exp_fid_slug}.md",
            mime="text/markdown",
            key=f"md_{index}_{exp_fid_slug}",
            use_container_width=True,
        )

    with col_d3:
        safe_planting_export = (
            {k: v for k, v in p_rec.items() if k not in ("workspace_key", "active_workspace_key")}
            if isinstance(p_rec, dict) and p_rec
            else None
        )
        clean_export = {
            "label": label,
            "field_id": field_id,
            "field_name": p_rec.get("field_name"),
            "planting_id": p_rec.get("planting_id"),
            "aoi": aoi_info,
            "farmer_reported_planting": safe_planting_export,
            "actual_sowing_date": (t_ctx or {}).get("actual_sowing_date"),
            "primary_acquisition_date": summary.get("primary_acquisition_date"),
            "primary_scene_id": summary.get("primary_scene_id"),
            "latest_real_observed_acquisition_date": summary.get("latest_real_observed_acquisition_date"),
            "latest_real_observed_scene_id": summary.get("latest_real_observed_scene_id"),
            "latest_real_passed_quality_checks": summary.get("latest_real_passed_quality_checks"),
            "latest_real_quality_note": summary.get("latest_real_quality_note"),
            "temporal_context": result.get("temporal_context"),
            "monitoring_summary": summary,
            "generated_at": datetime.now().isoformat(),
            "provenance": prov,
            "diagnosis": result.get("diagnosis"),
            "risk_level": result.get("risk_level"),
            "crop_type": result.get("crop_type"),
            "crop_confidence": result.get("crop_confidence"),
            "crop_scores": result.get("crop_scores"),
            "crop_evidence": result.get("crop_evidence"),
            "phenology_provenance": result.get("phenology_provenance"),
            "seasonal_series": result.get("seasonal_series"),
            "imagery_status": result.get("imagery_status"),
            "attempt_history": result.get("attempt_history"),
            "district": result.get("district"),
            "season": result.get("season"),
            "indices_quality": result.get("indices_quality"),
            "surface_fractions": result.get("surface_fractions"),
            "weather": result.get("weather"),
            "report_validation": result.get("report_validation"),
        }
        st.download_button(
            tr("⬇️ Download JSON Provenance & Data"),
            data=json.dumps(clean_export, indent=2),
            file_name=f"crop_health_provenance_{exp_fid_slug}.json",
            mime="application/json",
            key=f"json_{index}_{exp_fid_slug}",
            use_container_width=True,
        )
