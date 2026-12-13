from ui.language import tr
import folium
import html
import streamlit as st
from folium.plugins import Draw
import streamlit_folium
from utils.districts import AOI_PRESETS
from ui.maps import (
    _add_labelled_basemap,
    _add_parcel_outline_and_badge,
    _polygon_bounds,
    _tile_error_watcher_script,
)
from ui.session import (
    _clear_active_handoff,
    _close_workspace,
    _create_new_workspace,
    _open_workspace,
)
from utils.config import MAHARASHTRA_BBOX
from utils.field_store import list_saved_plantings
from utils.geo import (
    canonical_field_id,
    format_area_ha,
    point_radius_to_geojson,
    reconcile_drawn_polygons,
    validate_field_geometry,
    validate_polygon,
)


def _render_map_and_field_picker(
    workflow_mode: str,
    active_ws: str,
    validated_handoff: dict | None,
    restored_plan_field: dict | None,
    *,
    in_collapsed_expander: bool = False,
):
    ws_saved_list = list_saved_plantings(active_ws) if active_ws else []
    imported_saved_list = st.session_state.get("imported_saved_fields") or []
    seen_saved_pids = {r.get("planting_id") for r in ws_saved_list if r.get("planting_id")}
    all_saved_for_map = list(ws_saved_list) + [
        r for r in imported_saved_list if r.get("planting_id") not in seen_saved_pids
    ]

    if workflow_mode == "My fields":
        col_mf_map, col_mf_ctrl = st.columns([3, 2])
        with col_mf_ctrl:
            st.subheader(tr("Workspace Access & Privacy"))
            st.caption(
                "No shared global user list is kept. Anyone who has a workspace key can open and edit "
                "all saved records in that workspace. Keys are omitted from field cards and downloads."
            )
            if "myfields_ws_input" not in st.session_state:
                st.session_state["myfields_ws_input"] = active_ws
            st.text_input(
                tr("Private workspace key"),
                key="myfields_ws_input",
                type="password",
                placeholder="Paste your workspace key or create one",
            )
            c_ws1, c_ws2 = st.columns(2)
            with c_ws1:
                st.button(
                    tr("Open workspace"),
                    key="btn_open_ws",
                    on_click=_open_workspace,
                    args=("myfields_ws_input",),
                    use_container_width=True,
                )
            with c_ws2:
                st.button(
                    tr("New workspace key"),
                    key="btn_new_ws",
                    on_click=_create_new_workspace,
                    args=("myfields_ws_input",),
                    use_container_width=True,
                )
            if st.session_state.get("_ws_input_error"):
                st.warning(st.session_state["_ws_input_error"])
            if active_ws:
                st.success(f"Workspace unlocked ({len(ws_saved_list)} saved planting(s)).")
                with st.expander(tr("Show private workspace key & reopen link"), expanded=False):
                    st.caption("Keep this key private — anyone with it can view or modify saved records in this workspace.")
                    st.code(f"Key: {active_ws}\nReopen parameter: ?ws={active_ws}")
                st.button(
                    tr("Close workspace view"),
                    key="btn_close_ws",
                    on_click=_close_workspace,
                    use_container_width=True,
                )

        with col_mf_map:
            tile_choice = st.radio(
                tr("Map layer"),
                ["Streets (OSM)", "Satellite (Esri)"], format_func=tr,
                horizontal=True,
                key="mf_tile_choice",
            )
            first_s = all_saved_for_map[0] if all_saved_for_map else None
            if first_s and first_s.get("centroid_lat") is not None and first_s.get("centroid_lon") is not None:
                m_center = [first_s["centroid_lat"], first_s["centroid_lon"]]
                m_zoom = 14
            else:
                m_center = [18.30, 74.20]
                m_zoom = 11
            m_mf = folium.Map(location=m_center, zoom_start=m_zoom, tiles=None)
            folium.TileLayer("OpenStreetMap", name="Streets (OSM)", max_zoom=19, control=False).add_to(m_mf)
            if tile_choice == "Satellite (Esri)":
                folium.TileLayer(
                    tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                    attr="Esri, Maxar, Earthstar Geographics",
                    name="Satellite",
                    max_zoom=19,
                    control=False,
                ).add_to(m_mf)
            drawn_fids = set()
            for s_rec in all_saved_for_map:
                sfid = s_rec.get("field_id")
                if not sfid or sfid in drawn_fids or not s_rec.get("polygon_geojson"):
                    continue
                drawn_fids.add(sfid)
                folium.GeoJson(
                    s_rec["polygon_geojson"],
                    name=s_rec.get("field_name") or sfid,
                    style_function=lambda x: {
                        "fillColor": "#0d9488",
                        "color": "#0f766e",
                        "weight": 2.5,
                        "fillOpacity": 0.24,
                    },
                    tooltip=f"{s_rec.get('field_name') or sfid} ({format_area_ha(s_rec.get('area_ha'))})",
                ).add_to(m_mf)
            streamlit_folium.st_folium(
                m_mf,
                height=340,
                use_container_width=True,
                key=f"mf_overview_map_{st.session_state.get('map_render_nonce', 0)}",
            )

        return st.session_state.get("_last_aoi_mode", "Manual map drawing"), None, None, []

    # Plan a crop / Monitor a field: Selecting or drawing the field comes FIRST
    st.subheader(tr("1. Select or draw your field"))
    col_map, col_field_cfg = st.columns([2, 1])

    with col_field_cfg:
        if "aoi_mode" not in st.session_state:
            st.session_state["aoi_mode"] = st.session_state.get("_last_aoi_mode", "Manual map drawing")
        aoi_mode = st.radio(
            tr("Field selection method"),
            ["Manual map drawing", "Quick regional preset"], format_func=tr,
            key="aoi_mode",
            horizontal=True,
        )
        st.session_state["_last_aoi_mode"] = aoi_mode

        preset_name = None
        preset_poly = None
        if aoi_mode == "Quick regional preset":
            preset_keys = list(AOI_PRESETS.keys())
            active_h = st.session_state.get("active_monitoring_field")
            if (
                workflow_mode == "Monitor a field"
                and isinstance(active_h, dict)
                and active_h.get("source_preset_name") in preset_keys
            ):
                default_preset_idx = preset_keys.index(active_h["source_preset_name"])
            elif workflow_mode == "Plan a crop" and "Pune (Baramati)" in preset_keys:
                default_preset_idx = preset_keys.index("Pune (Baramati)")
            else:
                default_preset_idx = 0
            preset_name = st.selectbox(
                tr("Select preset location"),
                preset_keys,
                index=default_preset_idx,
                format_func=lambda k: f"{k} ({AOI_PRESETS[k]['district']} Dist.)",
            )
            p_info = AOI_PRESETS[preset_name]
            preset_poly = point_radius_to_geojson(p_info["lat"], p_info["lon"], p_info["radius_km"])
            is_v, v_msg = validate_polygon(preset_poly)
            st.info(
                f"📍 **{preset_name} ({p_info['district']})**\n\n"
                f"{p_info['description']} · Boundary check: {'Valid' if is_v else v_msg}"
            )
        else:
            if workflow_mode == "Plan a crop":
                st.info(
                    "Use the rectangle or polygon tool on the map to mark your Pune field (0.01 ha – 2,500 ha). "
                    "Use the trash tool or **Clear selected field** to start over."
                )
            else:
                st.info(
                    "Draw a field polygon on the map or switch to a **Quick regional preset** or reopen one of **My fields**."
                )

    with col_map:
        tile_choice = st.radio(
            tr("Basemap"),
            ["Satellite (Esri)", "Streets (OSM)"], format_func=tr,
            horizontal=True,
            key="main_tile_choice",
        )
        minx, miny, maxx, maxy = MAHARASHTRA_BBOX
        default_center = [(miny + maxy) / 2, (minx + maxx) / 2]

        active_preview = None
        if (
            workflow_mode == "Monitor a field"
            and validated_handoff
            and validated_handoff.get("polygon_geojson")
        ):
            active_preview = {
                "poly": validated_handoff["polygon_geojson"],
                "label": validated_handoff.get("field_label") or validated_handoff["field_id"],
                "fid": validated_handoff["field_id"],
                "area_ha": validated_handoff.get("area_ha"),
                "district": validated_handoff.get("district") or "Maharashtra",
                "crop": (validated_handoff.get("planting_record") or {}).get("actual_crop"),
            }
            target_slug = f"handoff_{validated_handoff['field_id']}"
        elif (
            workflow_mode == "Plan a crop"
            and restored_plan_field
            and restored_plan_field.get("polygon_geojson")
        ):
            active_preview = {
                "poly": restored_plan_field["polygon_geojson"],
                "label": restored_plan_field.get("field_name") or restored_plan_field["field_id"],
                "fid": restored_plan_field["field_id"],
                "area_ha": restored_plan_field.get("area_ha"),
                "district": restored_plan_field.get("district") or "Maharashtra",
                "crop": None,
            }
            target_slug = f"restored_{restored_plan_field['field_id']}"
        elif aoi_mode == "Quick regional preset" and preset_poly and preset_name:
            from utils.geo import validate_field_geometry
            preset_fid = canonical_field_id(preset_poly)
            preset_area = validate_field_geometry(preset_poly, restrict_to_maharashtra=False).get("area_ha")
            active_preview = {
                "poly": preset_poly,
                "label": f"Preset: {preset_name}",
                "fid": preset_fid,
                "area_ha": preset_area,
                "district": AOI_PRESETS[preset_name]["district"],
                "crop": None,
            }
            target_slug = f"preset_{preset_name}"
        else:
            # Keep m invariant in Manual map drawing so st_folium's hash_key never resets Draw state.
            target_slug = "manual"

        if active_preview is not None:
            b = _polygon_bounds(active_preview["poly"])
            map_center = [(b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2]
            map_zoom = 14
        elif workflow_mode == "Plan a crop":
            map_center = [18.30, 74.20]
            map_zoom = 14
        else:
            map_center = default_center
            map_zoom = 6

        m = folium.Map(location=map_center, zoom_start=map_zoom, tiles=None)
        _add_labelled_basemap(m, tile_choice)

        if active_preview is not None:
            fit_b = _add_parcel_outline_and_badge(
                m,
                active_preview["poly"],
                basemap=tile_choice,
                field_label=active_preview["label"],
                field_id=active_preview["fid"],
                area_ha=active_preview["area_ha"],
                district=active_preview["district"],
                farmer_reported_crop=active_preview["crop"],
            )
            m.fit_bounds(fit_b, padding=(30, 30))

        picker_bm_label = (
            "Satellite (Esri) + Place Names"
            if tile_choice == "Satellite (Esri)"
            else "Streets (OpenStreetMap)"
        )
        picker_field_txt = (
            f"<div><b>Parcel:</b> {html.escape(str(active_preview['label']))} ({html.escape(str(active_preview['fid']))})</div>"
            if active_preview is not None
            else "<div>Draw a parcel or choose a preset on the right.</div>"
        )
        m.get_root().html.add_child(
            folium.Element(
                f"""
                <div style="position: fixed; bottom: 12px; left: 12px; z-index: 9999; max-width: min(275px, 84vw);
                            background: rgba(255,255,255,0.94); padding: 6px 9px; border-radius: 7px;
                            border: 1px solid rgba(28,38,31,0.16); box-shadow: 0 2px 6px rgba(0,0,0,0.2);
                            font-family: sans-serif; font-size: 11px; line-height: 1.3; color: #1f2937;">
                  <div><b>Basemap:</b> {html.escape(picker_bm_label)}</div>
                  {picker_field_txt}
                  <div id="agrisense-picker-tile-warn" style="display:none;margin-top:4px;padding:3px 6px;border-radius:4px;background:#fee2e2;color:#991b1b;font-weight:700;font-size:10px;">Imagery tiles failed to load (network offline or blocked).</div>
                </div>
                {_tile_error_watcher_script("agrisense-picker-tile-warn")}
                """
            )
        )

        Draw(
            export=False,
            draw_options={
                "polygon": True,
                "rectangle": True,
                "circle": False,
                "circlemarker": False,
                "marker": False,
                "polyline": False,
            },
            edit_options={"edit": True, "remove": True},
        ).add_to(m)

        bm_slug_p = "sat" if tile_choice == "Satellite (Esri)" else "osm"
        area_key = f"area_map_{st.session_state.get('map_render_nonce', 0)}_{bm_slug_p}_{aoi_mode}_{target_slug}"
        map_instance_id = f"{area_key}|{'collapsed' if in_collapsed_expander else 'open'}"

        drawn_fg = None
        retained_polys = st.session_state.get("_saved_drawn_polys") or []
        if aoi_mode == "Manual map drawing" and active_preview is None and retained_polys:
            drawn_fg = folium.FeatureGroup(name="Selected Drawn Parcel(s)")
            for d_idx, dp in enumerate(retained_polys, start=1):
                try:
                    d_fid = canonical_field_id(dp)
                    d_area = validate_field_geometry(dp, restrict_to_maharashtra=False).get("area_ha")
                    _add_parcel_outline_and_badge(
                        drawn_fg,
                        dp,
                        basemap=tile_choice,
                        field_label=f"Area {d_idx}" if len(retained_polys) > 1 else "Drawn parcel",
                        field_id=d_fid,
                        area_ha=d_area,
                        district="Maharashtra",
                    )
                except Exception:
                    pass

        map_data = streamlit_folium.st_folium(
            m,
            height=320,
            use_container_width=True,
            feature_group_to_add=drawn_fg,
            key=area_key,
        )

    drawn_polygons, next_inst, next_had_live = reconcile_drawn_polygons(
        map_data,
        aoi_mode=aoi_mode,
        map_instance_id=map_instance_id,
        prev_saved=st.session_state.get("_saved_drawn_polys"),
        prev_instance_id=st.session_state.get("_drawn_map_instance_id"),
        prev_instance_had_live=bool(st.session_state.get("_drawn_instance_had_live")),
    )
    if aoi_mode == "Manual map drawing":
        st.session_state["_saved_drawn_polys"] = list(drawn_polygons)
        st.session_state["_last_drawn_polys"] = list(drawn_polygons)
        st.session_state["_drawn_map_instance_id"] = next_inst
        st.session_state["_drawn_instance_had_live"] = next_had_live
    else:
        st.session_state["_drawn_map_instance_id"] = next_inst
        st.session_state["_drawn_instance_had_live"] = False

    return aoi_mode, preset_name, preset_poly, drawn_polygons


def _render_selected_field_ribbon(
    *,
    field_id: str | None,
    field_name: str | None,
    area_ha: float | None,
    district: str | None,
    can_clear: bool,
) -> None:
    if not field_id:
        return
    name_txt = html.escape(field_name or field_id)
    id_txt = f" ({html.escape(field_id)})" if field_name and field_name != field_id else ""
    area_txt = format_area_ha(area_ha) if area_ha is not None else "Area pending"
    dist_txt = html.escape(district or "Maharashtra")
    col_info, col_btn = st.columns([4, 1])
    with col_info:
        st.markdown(
            f'<div class="agri-field-ribbon">'
            f'📌 <b>Selected field:</b> {name_txt}{id_txt} · '
            f'<b>Area:</b> {html.escape(area_txt)} · '
            f'<b>Location:</b> {dist_txt}'
            f"</div>",
            unsafe_allow_html=True,
        )
    with col_btn:
        if can_clear:
            st.button(
                tr("Clear selected field"),
                key="clear_selected_field_top",
                on_click=_clear_active_handoff,
                use_container_width=True,
            )
