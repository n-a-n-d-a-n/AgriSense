import folium
import html
import numpy as np
from shapely.geometry import shape
from utils.colormap import confidence_to_rgba, ndvi_to_rgba
from utils.geo import format_area_ha


def _result_legend_html(
    *,
    overlay_mode: str,
    imagery_source: str,
    primary_acq_date: str | None,
    latest_real_date: str | None,
    is_synthetic: bool,
    imagery_status: str | None,
) -> str:
    if overlay_mode == "NDVI (Vigor)":
        scale_html = (
            '<div style="font-weight:700;color:#111827;">Index: NDVI (Vigor)</div>'
            '<div style="height:8px;width:100%;margin:4px 0 2px;border-radius:4px;'
            'background:linear-gradient(90deg,#a50026 0%,#fdae61 50%,#006837 100%);border:1px solid #0002;"></div>'
            '<div style="display:flex;justify-content:space-between;font-size:10px;color:#4b5563;">'
            '<span>-1.0 (Water/Bare)</span><span>0.0</span><span>+1.0 (Dense)</span></div>'
        )
    elif overlay_mode == "Crop-match confidence":
        scale_html = (
            '<div style="font-weight:700;color:#111827;">Overlay: Crop-match confidence</div>'
            '<div style="height:8px;width:100%;margin:4px 0 2px;border-radius:4px;'
            'background:linear-gradient(90deg,#440154 0%,#21918c 50%,#fde725 100%);border:1px solid #0002;"></div>'
            '<div style="display:flex;justify-content:space-between;font-size:10px;color:#4b5563;">'
            '<span>0% (Low)</span><span>50%</span><span>100% (High)</span></div>'
        )
    else:
        scale_html = (
            '<div style="font-weight:700;color:#111827;">Overlay: Hidden (Basemap only)</div>'
            '<div style="font-size:10px;color:#4b5563;margin-top:2px;">Field outline &amp; label preserved.</div>'
        )

    date_txt = html.escape(str(primary_acq_date or "Unavailable"))
    src_txt = html.escape(str(imagery_source or "Unknown source"))
    status_badge = ""
    if imagery_status == "insufficient_clear_imagery":
        status_badge = (
            '<div style="margin-top:4px;padding:2px 6px;border-radius:4px;background:#fef3c7;'
            'color:#92400e;font-weight:700;font-size:10px;">INSUFFICIENT CLEAR IMAGERY</div>'
        )
    elif is_synthetic:
        status_badge = (
            '<div style="margin-top:4px;padding:2px 6px;border-radius:4px;background:#e0f2fe;'
            'color:#075985;font-weight:700;font-size:10px;">SYNTHETIC MOCK RASTER (DEMO ONLY)</div>'
        )

    newer_note = ""
    if latest_real_date and primary_acq_date and str(latest_real_date)[:10] != str(primary_acq_date)[:10]:
        newer_note = (
            f'<div style="font-size:10px;color:#4b5563;margin-top:2px;">'
            f'Newer seasonal pass logged: {html.escape(str(latest_real_date)[:10])}</div>'
        )

    return f"""
    <div style="position: fixed; bottom: 16px; left: 12px; z-index: 9999; max-width: min(260px, 82vw);
                background: rgba(255,255,255,0.95); padding: 8px 10px; border-radius: 8px;
                border: 1px solid rgba(28,38,31,0.16); box-shadow: 0 2px 6px rgba(0,0,0,0.22);
                font-family: sans-serif; font-size: 11px; line-height: 1.35; color: #1f2937;">
      {scale_html}
      <div style="margin-top:5px;border-top:1px solid #e5e7eb;padding-top:4px;">
        <div><b>Source:</b> {src_txt}</div>
        <div><b>Pixel scene date:</b> {date_txt}</div>
        {newer_note}
        {status_badge}
        <div id="agrisense-tile-warn" style="display:none;margin-top:4px;padding:3px 6px;border-radius:4px;background:#fee2e2;color:#991b1b;font-weight:700;font-size:10px;">Basemap tiles failed to load (network offline or blocked).</div>
      </div>
    </div>
    {_tile_error_watcher_script("agrisense-tile-warn")}
    """


def _tile_error_watcher_script(warn_id: str) -> str:
    return f"""
    <script>
      (function() {{
        var attachTileWatcher = function() {{
          for (var k in window) {{
            if (k.indexOf("map_") === 0 && window[k] && typeof window[k].on === "function") {{
              window[k].eachLayer(function(layer) {{
                if (layer && typeof layer.on === "function" && layer._url) {{
                  layer.on("tileerror", function(ev) {{
                    var el = document.getElementById("{warn_id}");
                    if (el) {{
                      var src = (ev && ev.tile && ev.tile.src) ? ev.tile.src : (layer._url || "tile server");
                      var host = src;
                      try {{ host = new URL(src).hostname; }} catch (e) {{}}
                      el.textContent = "Imagery tiles failed to load from " + host + " (offline, blocked, or unreachable). Switch basemap or check connection.";
                      el.style.display = "block";
                    }}
                  }});
                }}
              }});
            }}
          }}
        }};
        setTimeout(attachTileWatcher, 350);
      }})();
    </script>
    """


def _add_labelled_basemap(m: folium.Map, basemap: str) -> None:
    if basemap == "Streets (OSM)":
        folium.TileLayer("OpenStreetMap", name="Streets (OSM)", max_zoom=19).add_to(m)
    else:
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri, Maxar, Earthstar Geographics",
            name="Satellite (Esri)",
            max_zoom=19,
        ).add_to(m)
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
            attr="Esri Reference (World Boundaries & Places)",
            name="Place names & boundaries (Esri)",
            max_zoom=19,
            overlay=True,
            control=True,
            show=True,
        ).add_to(m)


def _add_parcel_outline_and_badge(
    m: folium.Map,
    polygon_geojson: dict,
    *,
    basemap: str = "Satellite (Esri)",
    field_label: str | None = None,
    field_id: str | None = None,
    area_ha: float | None = None,
    district: str | None = None,
    farmer_reported_crop: str | None = None,
    tooltip_txt: str | None = None,
) -> list[list[float]]:
    bounds = _polygon_bounds(polygon_geojson)
    center = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2]
    disp_name = html.escape(str(field_label or field_id or "Selected Field"))
    fid_str = html.escape(str(field_id or ""))
    area_str = format_area_ha(area_ha) if area_ha is not None else "-"
    dist_str = html.escape(str(district or "Maharashtra"))
    hover_txt = tooltip_txt or f"{disp_name} ({fid_str}) · {area_str} · {dist_str}"

    outline_color = "#fbbf24" if basemap == "Satellite (Esri)" else "#14532d"
    folium.GeoJson(
        {"type": "Feature", "geometry": polygon_geojson, "properties": {"label": hover_txt}},
        style_function=lambda _f, c=outline_color: {
            "fillColor": "transparent",
            "color": c,
            "weight": 3.5,
            "fillOpacity": 0.08,
        },
        tooltip=folium.GeoJsonTooltip(fields=["label"], aliases=["Field:"]),
        name=f"Selected Field ({fid_str or disp_name})",
    ).add_to(m)

    badge_sub = f"{area_str} · {dist_str}" + (f" · Farmer: {html.escape(farmer_reported_crop)}" if farmer_reported_crop else "")
    label_lat = bounds[1][0] - (bounds[1][0] - bounds[0][0]) * 0.06
    id_suffix = f" ({fid_str})" if fid_str and fid_str not in disp_name else ""
    folium.Marker(
        location=[label_lat, center[1]],
        icon=folium.DivIcon(
            icon_size=(245, 42),
            icon_anchor=(122, 21),
            html=(
                f'<div style="background:rgba(17,24,39,0.88);color:#f9fafb;padding:3px 8px;'
                f'border-radius:6px;border:1.5px solid {outline_color};font-size:10px;line-height:1.25;'
                f'text-align:center;box-shadow:0 1px 4px rgba(0,0,0,0.4);white-space:nowrap;'
                f'max-width:245px;overflow:hidden;text-overflow:ellipsis;">'
                f'<b>{disp_name}</b>{id_suffix}<br/><span style="color:#d1fae5;">{badge_sub}</span></div>'
            ),
        ),
    ).add_to(m)
    return bounds


def _polygon_bounds(geojson: dict):
    minx, miny, maxx, maxy = shape(geojson).bounds
    return [[miny, minx], [maxy, maxx]]


def _to_uint8_rgba(rgba: np.ndarray) -> np.ndarray:
    return (np.clip(rgba, 0, 1) * 255).astype(np.uint8)


def _build_result_map(
    polygon_geojson: dict,
    ndvi: np.ndarray,
    confidence_map: np.ndarray,
    crop_type: str,
    *,
    basemap: str = "Satellite (Esri)",
    overlay_mode: str = "NDVI (Vigor)",
    field_label: str | None = None,
    field_id: str | None = None,
    area_ha: float | None = None,
    district: str | None = None,
    farmer_reported_crop: str | None = None,
    imagery_source: str = "Copernicus Sentinel-2 L2A",
    primary_acq_date: str | None = None,
    latest_real_date: str | None = None,
    is_synthetic: bool = False,
    imagery_status: str | None = None,
    mean_ndvi: float | None = None,
) -> folium.Map:
    bounds = _polygon_bounds(polygon_geojson)
    center = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2]
    m = folium.Map(location=center, tiles=None, zoom_start=14)
    _add_labelled_basemap(m, basemap)
    m.fit_bounds(bounds, padding=(34, 34))

    if overlay_mode == "NDVI (Vigor)" and ndvi is not None:
        folium.raster_layers.ImageOverlay(
            image=_to_uint8_rgba(ndvi_to_rgba(ndvi)),
            bounds=bounds,
            opacity=0.62,
            name=f"NDVI ({primary_acq_date or 'scene'})",
        ).add_to(m)
    elif overlay_mode == "Crop-match confidence" and confidence_map is not None:
        folium.raster_layers.ImageOverlay(
            image=_to_uint8_rgba(confidence_to_rgba(confidence_map)),
            bounds=bounds,
            opacity=0.55,
            name="Crop-match confidence",
        ).add_to(m)

    disp_name = html.escape(str(field_label or field_id or "Selected Field"))
    fid_str = html.escape(str(field_id or ""))
    area_str = format_area_ha(area_ha) if area_ha is not None else "-"
    dist_str = html.escape(str(district or "Maharashtra"))
    ndvi_str = f"{mean_ndvi:.3f}" if mean_ndvi is not None else "N/A"
    crop_line = (
        f" · Farmer-reported: {html.escape(farmer_reported_crop)}"
        if farmer_reported_crop
        else ""
    )
    tooltip_txt = (
        f"{disp_name} ({fid_str}) · {area_str} · {dist_str} · "
        f"NDVI {ndvi_str} ({primary_acq_date or 'N/A'}){crop_line}"
    )

    _add_parcel_outline_and_badge(
        m,
        polygon_geojson,
        basemap=basemap,
        field_label=field_label,
        field_id=field_id,
        area_ha=area_ha,
        district=district,
        farmer_reported_crop=farmer_reported_crop,
        tooltip_txt=tooltip_txt,
    )

    m.get_root().html.add_child(
        folium.Element(
            _result_legend_html(
                overlay_mode=overlay_mode,
                imagery_source=imagery_source,
                primary_acq_date=primary_acq_date,
                latest_real_date=latest_real_date,
                is_synthetic=is_synthetic,
                imagery_status=imagery_status,
            )
        )
    )
    return m
