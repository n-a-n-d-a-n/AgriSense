"""Pixel layers on the common parcel grid; masked pixels stay transparent."""
from datetime import date

import numpy as np
from agents.geo_agent import _compute_indices
from utils.earth_search import fetch_imagery_earth_search


def read_dated_ndvi(polygon, day, scene_id):
    when = date.fromisoformat(day)
    bands, _, meta = fetch_imagery_earth_search(
        {"polygon_geojson": polygon, "date_start": when, "date_end": when, "required_scene_id": scene_id})
    if meta.get("scene_id") != scene_id or str(meta.get("datetime", ""))[:10] != day:
        raise ValueError("Requested scene is unavailable.")
    indices = _compute_indices(bands, is_synthetic=False, polygon_geojson=polygon)
    return indices["crop_ndvi"]


def ndvi_change(earlier, later):
    # Caller fetches both on the same polygon's deterministic WGS84 sampling grid.
    if earlier.shape != later.shape:
        raise ValueError("Different parcel grids cannot be compared.")
    return np.where(np.isfinite(earlier) & np.isfinite(later), later - earlier, np.nan)


def anomaly_zones(ndvi, margin=.15):
    values = np.asarray(ndvi, dtype=float)
    valid = np.isfinite(values)
    zones = np.full(values.shape, np.nan)
    if valid.sum() >= 2:
        delta = values - np.median(values[valid])
        zones[valid & (np.abs(delta) >= margin)] = delta[valid & (np.abs(delta) >= margin)]
    return zones
