import folium
import numpy as np
import streamlit as st
from matplotlib import colormaps

from ui.language import tr
from ui.maps import _polygon_bounds
from utils.field_layers import anomaly_zones, ndvi_change, read_dated_ndvi

_cached_scene = st.cache_data(ttl=3600, max_entries=16, show_spinner=False)(read_dated_ndvi)


def add_observation_layers(map_object, result, key):
    polygon = result["polygon_geojson"]
    bounds = _polygon_bounds(polygon)
    prov = result.get("provenance") or {}

    def add(data, name, palette, low, high, show):
        rgba = colormaps[palette](np.clip((data - low) / (high - low), 0, 1), bytes=True)
        rgba[..., 3] = np.where(np.isfinite(data), 200, 0)
        folium.raster_layers.ImageOverlay(image=rgba, bounds=bounds, name=name, show=show).add_to(map_object)

    pixels = result.get("crop_ndvi")
    if pixels is not None and result.get("imagery_status") == "accepted":
        add(anomaly_zones(pixels), "Parcel NDVI deviation ≥ 0.15 (red: below / green: above median)",
            "RdYlGn", -.3, .3, False)
    scenes = {str(s["date"])[:10]: s["scene_id"] for s in result.get("seasonal_series") or []
              if s.get("date") and s.get("scene_id") and s.get("is_synthetic") is False
              and s.get("mean_ndvi") is not None and (s.get("usable_pixel_pct") or 0) >= 20}
    if len(scenes) >= 2 and prov.get("execution_mode") == "live" and st.checkbox(tr("Compare dated NDVI maps"), key=f"compare-{key}"):
        days = sorted(scenes)
        first, last = st.select_slider(tr("Observation dates"), days, value=(days[0], days[-1]), key=f"dates-{key}")
        try:
            earlier = _cached_scene(polygon, first, scenes[first])
            later = _cached_scene(polygon, last, scenes[last])
            add(later, f"NDVI · {last}", "RdYlGn", -1, 1, False)
            add(earlier, f"NDVI · {first}", "RdYlGn", -1, 1, False)
            add(ndvi_change(earlier, later), f"NDVI change {last} minus {first} (red: decrease / green: increase)",
                "RdYlGn", -.5, .5, True)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError):
            st.info(tr("Dated pixels unavailable."))
    folium.LayerControl(collapsed=True).add_to(map_object)
