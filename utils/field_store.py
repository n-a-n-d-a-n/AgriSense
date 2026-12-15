"""
Workspace-Scoped Persistent Field & Planting Store
--------------------------------------------------
Supports Milestone 9:
  1. Explicitly local private workspace persistence keyed by user-held workspace keys
     (never exposing all users' saved fields through a shared global directory list).
  2. Portable JSON export/import of confirmed planting records across browser sessions.
  3. Idempotent saves (repeated saves update rather than duplicate) while preserving
     distinct plantings/seasons on the same parcel geometry (distinct planting_id).
  4. Immutable per-run monitoring assessment log separate from planting records.
"""
import hashlib
import json
import os
import re
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from utils.geo import MIN_FIELD_AREA_HA, canonical_field_id, validate_field_geometry
from utils.history import get_data_dir

MAX_ASSESSMENTS = 100
_WS_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")


def generate_private_workspace_key() -> str:
    """Create a fresh high-entropy local workspace key."""
    return f"ws-{secrets.token_hex(16)}"


def normalize_workspace_key(workspace_key: Optional[str]) -> Optional[str]:
    clean = (workspace_key or "").strip()
    if not clean or not _WS_KEY_RE.fullmatch(clean):
        return None
    return clean


def _workspace_file_path(workspace_key: str, data_dir: Optional[str] = None) -> Tuple[str, str]:
    clean = normalize_workspace_key(workspace_key)
    if not clean:
        raise ValueError("Workspace key must be 3-64 characters using letters, digits, hyphens, or underscores.")
    ws_hash = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]
    base_dir = data_dir or get_data_dir()
    ws_dir = os.path.join(base_dir, "workspaces")
    return os.path.join(ws_dir, f"ws_{ws_hash}.json"), ws_hash


def compute_planting_id(
    field_id: str,
    actual_crop: str,
    actual_sowing_date: str,
    actual_variety: Optional[str] = None,
) -> str:
    """Deterministic planting key distinguishing crops/dates/varieties on the same field."""
    crop_n = (actual_crop or "").strip().lower()
    var_n = (actual_variety or "").strip().lower()
    sow_n = str(actual_sowing_date or "").strip()[:10]
    raw = f"{field_id}|{crop_n}|{sow_n}|{var_n}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10].upper()
    return f"PLT-{digest}"


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.{secrets.token_hex(4)}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp_path, path)


def load_workspace(workspace_key: Optional[str], data_dir: Optional[str] = None) -> Dict[str, Any]:
    """Load private workspace data cleanly; returns empty store if nonexistent."""
    path, ws_hash = _workspace_file_path(workspace_key or "", data_dir=data_dir)
    if not os.path.exists(path):
        return {
            "schema_version": 1,
            "workspace_hash": ws_hash,
            "plantings": {},
            "assessments": [],
        }
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Invalid workspace JSON structure")
        data.setdefault("schema_version", 1)
        data.setdefault("workspace_hash", ws_hash)
        data.setdefault("plantings", {})
        data.setdefault("assessments", [])
        return data
    except Exception:
        return {
            "schema_version": 1,
            "workspace_hash": ws_hash,
            "plantings": {},
            "assessments": [],
        }


def save_planting_to_workspace(
    workspace_key: str,
    planting_record: Dict[str, Any],
    *,
    field_name: Optional[str] = None,
    data_dir: Optional[str] = None,
) -> Tuple[Dict[str, Any], str]:
    """Persist a validated planting confirmation into a private workspace store.

    Returns (saved_record, action) where action is 'created' or 'updated'.
    Repeated saves of the exact same planting deduplicate via planting_id.
    """
    if not isinstance(planting_record, dict) or not planting_record.get("polygon_geojson"):
        raise ValueError("Cannot save field: validated polygon geometry is required.")
    if not (planting_record.get("actual_crop") or "").strip():
        raise ValueError("Cannot save field: actual crop is missing.")
    if not (planting_record.get("actual_sowing_date") or "").strip():
        raise ValueError("Cannot save field: actual sowing date is missing.")

    poly = planting_record["polygon_geojson"]
    val = validate_field_geometry(
        poly,
        min_area_ha=MIN_FIELD_AREA_HA,
        max_area_ha=2500.0,
        warn_max_area_ha=500.0,
        restrict_to_maharashtra=False,
    )
    if not val["validation_passed"]:
        raise ValueError(" ".join(val["validation_errors"]) or "Invalid geometry; cannot save.")

    fid = canonical_field_id(poly)
    if planting_record.get("field_id") and planting_record["field_id"] != fid:
        raise ValueError(f"Field ID mismatch ({planting_record.get('field_id')} vs {fid}).")

    actual_crop = str(planting_record["actual_crop"]).strip()
    actual_variety = planting_record.get("actual_variety")
    actual_sow = str(planting_record["actual_sowing_date"]).strip()[:10]
    planting_id = compute_planting_id(fid, actual_crop, actual_sow, actual_variety)

    clean_name = (field_name or planting_record.get("field_name") or "").strip()
    if not clean_name:
        clean_name = f"{actual_crop} ({fid})"

    now_iso = datetime.now().isoformat(timespec="seconds")
    path, ws_hash = _workspace_file_path(workspace_key, data_dir=data_dir)
    store = load_workspace(workspace_key, data_dir=data_dir)

    existing = store["plantings"].get(planting_id)
    created_at = existing.get("created_at") if isinstance(existing, dict) else now_iso
    action = "updated" if isinstance(existing, dict) else "created"

    saved_rec = {
        **planting_record,
        "planting_id": planting_id,
        "field_id": fid,
        "field_name": clean_name,
        "area_m2": val["area_m2"],
        "area_ha": val["area_ha"],
        "area_hectares": val["area_ha"],
        "area_km2": val["area_km2"],
        "bbox_width_m": val["bbox_width_m"],
        "bbox_height_m": val["bbox_height_m"],
        "centroid_lat": val["centroid_lat"],
        "centroid_lon": val["centroid_lon"],
        "storage_scope": "private_local_workspace",
        "persistence": "local_workspace",
        "workspace_hash": ws_hash,
        "saved_at": now_iso,
        "created_at": created_at,
        "updated_at": now_iso,
    }
    store["plantings"][planting_id] = saved_rec
    _atomic_write_json(path, store)
    return saved_rec, action


def list_saved_plantings(
    workspace_key: Optional[str],
    data_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return all saved plantings inside the requested workspace, newest updated first."""
    if not normalize_workspace_key(workspace_key):
        return []
    store = load_workspace(workspace_key, data_dir=data_dir)
    items = list((store.get("plantings") or {}).values())
    items.sort(key=lambda r: (r.get("updated_at") or "", r.get("actual_sowing_date") or ""), reverse=True)
    return items


def delete_saved_planting(
    workspace_key: str,
    planting_id: str,
    data_dir: Optional[str] = None,
) -> bool:
    path, _ = _workspace_file_path(workspace_key, data_dir=data_dir)
    store = load_workspace(workspace_key, data_dir=data_dir)
    if planting_id in store.get("plantings", {}):
        del store["plantings"][planting_id]
        _atomic_write_json(path, store)
        return True
    return False


def save_assessment_to_workspace(
    workspace_key: str,
    result: Dict[str, Any],
    *,
    field_name: Optional[str] = None,
    data_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Append an immutable imagery assessment snapshot without rewriting prior runs."""
    path, ws_hash = _workspace_file_path(workspace_key, data_dir=data_dir)
    store = load_workspace(workspace_key, data_dir=data_dir)

    prov = result.get("provenance") or {}
    aoi = prov.get("aoi") or {}
    ms = result.get("monitoring_summary") or {}
    tc = result.get("temporal_context") or {}
    prec = result.get("planting_record") or {}
    fid = result.get("field_id") or aoi.get("field_id") or ms.get("field_id")

    now_iso = datetime.now().isoformat(timespec="seconds")
    asm_seed = f"{fid}|{prec.get('planting_id')}|{prov.get('scene_id')}|{now_iso}|{secrets.token_hex(3)}"
    asm_id = f"ASM-{hashlib.sha256(asm_seed.encode('utf-8')).hexdigest()[:10].upper()}"

    actual_sow = ms.get("farmer_reported_sowing_date") or prec.get("actual_sowing_date")
    seasonal_clean = []
    for obs in (result.get("seasonal_series") or []):
        if isinstance(obs, dict):
            seasonal_clean.append(
                {
                    "date": obs.get("date"),
                    "scene_id": obs.get("scene_id"),
                    "cloud_cover_pct": obs.get("cloud_cover_pct"),
                    "usable_pixel_pct": obs.get("usable_pixel_pct"),
                    "mean_ndvi": obs.get("mean_ndvi"),
                    "passed_quality_checks": obs.get("passed_quality_checks"),
                }
            )
    entry = {
        "assessment_id": asm_id,
        "planting_id": prec.get("planting_id"),
        "field_id": fid,
        "field_name": field_name or prec.get("field_name") or fid,
        "farmer_reported_crop": ms.get("farmer_reported_crop") or prec.get("actual_crop"),
        "farmer_reported_variety": ms.get("farmer_reported_variety") or prec.get("actual_variety"),
        "farmer_reported_sowing_date": actual_sow,
        "actual_sowing_date": actual_sow,
        "primary_scene_id": ms.get("primary_scene_id") or prov.get("scene_id"),
        "primary_acquisition_date": ms.get("primary_acquisition_date") or tc.get("primary_acquisition_date"),
        "primary_days_since_sowing": ms.get("primary_days_since_sowing"),
        "latest_real_observed_acquisition_date": ms.get("latest_real_observed_acquisition_date"),
        "latest_real_observed_scene_id": ms.get("latest_real_observed_scene_id"),
        "latest_real_days_since_sowing": ms.get("latest_real_days_since_sowing"),
        "latest_real_passed_quality_checks": bool(ms.get("latest_real_passed_quality_checks", tc.get("latest_real_passed_quality_checks", False))),
        "latest_real_quality_note": ms.get("latest_real_quality_note") or tc.get("latest_real_quality_note"),
        "primary_is_older_than_latest_seasonal": ms.get("primary_is_older_than_latest_seasonal", False),
        "provider": prov.get("provider"),
        "imagery_provider": prov.get("provider"),
        "execution_mode": prov.get("execution_mode"),
        "is_synthetic_imagery": bool(prov.get("is_synthetic_imagery", True)),
        "imagery_status": result.get("imagery_status"),
        "diagnosis": result.get("diagnosis"),
        "risk_level": result.get("risk_level"),
        "baseline_status": result.get("baseline_status"),
        "ndvi_anomaly": result.get("ndvi_anomaly"),
        "crop_decision_status": result.get("crop_decision_status"),
        "crop_type": result.get("crop_type"),
        "usable_pixel_pct": ms.get("usable_pixel_pct"),
        "aoi_usable_pct": ms.get("usable_pixel_pct"),
        "mean_ndvi": ms.get("mean_ndvi"),
        "seasonal_series": seasonal_clean,
        "recorded_at": now_iso,
        "saved_at": now_iso,
        "workspace_hash": ws_hash,
    }
    assessments = list(store.get("assessments") or [])
    assessments.append(entry)
    store["assessments"] = assessments[-MAX_ASSESSMENTS:]
    _atomic_write_json(path, store)
    return entry


def list_workspace_assessments(
    workspace_key: Optional[str],
    *,
    field_id: Optional[str] = None,
    planting_id: Optional[str] = None,
    data_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List immutable historical assessments for a workspace (optionally filtered)."""
    if not normalize_workspace_key(workspace_key):
        return []
    store = load_workspace(workspace_key, data_dir=data_dir)
    items = list(store.get("assessments") or [])
    if field_id:
        items = [a for a in items if a.get("field_id") == field_id]
    if planting_id:
        items = [a for a in items if a.get("planting_id") == planting_id]
    return items


def serialize_planting_export(planting_record: Dict[str, Any]) -> str:
    """Export a single planting record as a self-contained portable JSON bundle."""
    safe_record = {
        k: v
        for k, v in (planting_record or {}).items()
        if k not in ("workspace_key", "active_workspace_key")
    }
    bundle = {
        "export_type": "agrisense_saved_planting",
        "schema_version": 1,
        "planting_record": safe_record,
    }
    return json.dumps(bundle, indent=2)


def parse_imported_planting(raw_json: Any) -> Dict[str, Any]:
    """Validate and normalize an imported saved-field JSON bundle."""
    if isinstance(raw_json, (bytes, bytearray)):
        raw_json = raw_json.decode("utf-8")
    obj = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    if not isinstance(obj, dict):
        raise ValueError("Imported file is not a valid JSON object.")
    rec = obj.get("planting_record") if "planting_record" in obj else obj
    if not isinstance(rec, dict) or not rec.get("polygon_geojson"):
        raise ValueError("Imported file does not contain a valid planting record with polygon geometry.")

    val = validate_field_geometry(
        rec["polygon_geojson"],
        min_area_ha=MIN_FIELD_AREA_HA,
        max_area_ha=2500.0,
        warn_max_area_ha=500.0,
        restrict_to_maharashtra=False,
    )
    if not val["validation_passed"]:
        raise ValueError(" ".join(val["validation_errors"]) or "Imported field geometry is invalid.")

    fid = canonical_field_id(rec["polygon_geojson"])
    if rec.get("field_id") and rec["field_id"] != fid:
        raise ValueError(f"Imported field ID ({rec.get('field_id')}) does not match its polygon geometry ({fid}).")
    if not (rec.get("actual_crop") or "").strip() or not (rec.get("actual_sowing_date") or "").strip():
        raise ValueError("Imported planting record is missing actual crop or actual sowing date.")

    planting_id = compute_planting_id(fid, rec["actual_crop"], rec["actual_sowing_date"], rec.get("actual_variety"))
    return {
        **rec,
        "field_id": fid,
        "planting_id": rec.get("planting_id") or planting_id,
        "area_m2": val["area_m2"],
        "area_ha": val["area_ha"],
        "area_hectares": val["area_ha"],
        "area_km2": val["area_km2"],
        "bbox_width_m": val["bbox_width_m"],
        "bbox_height_m": val["bbox_height_m"],
        "centroid_lat": val["centroid_lat"],
        "centroid_lon": val["centroid_lon"],
    }
