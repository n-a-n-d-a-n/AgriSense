"""Scheduled local operator job. Workspace hashes are never exposed globally in the UI."""
import json
import logging
import math
import os
from datetime import date, timedelta
from pathlib import Path

from agents.graph import run_pipeline
from utils.alerts import deliver, eligible, record_observation
from utils.history import get_data_dir
from utils.planting import build_monitoring_summary


def run_alerts(today=None):
    today = today or date.today()
    threshold = os.getenv("ALERT_RISK_THRESHOLD") or "high"
    margin = float(os.getenv("ALERT_NDVI_MARGIN") or .15)
    totals = {"checked": 0, "alerts": 0, "errors": 0}
    for path in sorted((Path(get_data_dir()) / "workspaces").glob("ws_*.json")):
        try:
            store = json.loads(path.read_text())
        except (ValueError, OSError):
            totals["errors"] += 1
            continue
        workspace = path.stem.removeprefix("ws_")
        for planting, rec in store["plantings"].items():
            try:
                start = max(today - timedelta(days=14), date.fromisoformat(rec["actual_sowing_date"]))
                if start > today:
                    continue
                result = run_pipeline(rec["polygon_geojson"], start, today, imagery_provider="earth_search",
                                      field_id=rec["field_id"], planting_record=rec)
                totals["checked"] += 1
                if result.get("error"):
                    totals["errors"] += 1
                    continue
                summary = build_monitoring_summary(result)
                prov = result.get("provenance") or {}
                delta = result.get("ndvi_anomaly")
                current = {
                    "execution_mode": prov.get("execution_mode"), "is_synthetic_imagery": prov.get("is_synthetic_imagery"),
                    "imagery_status": result.get("imagery_status"), "risk_level": result.get("risk_level"),
                    "baseline_status": result.get("baseline_status"),
                    "ndvi_anomaly": float(delta) if delta is not None and math.isfinite(delta) else None,
                    "primary_acquisition_date": summary.get("primary_acquisition_date"),
                    "primary_scene_id": summary.get("primary_scene_id"),
                }
                latest = max((r for r in store["assessments"] if r.get("planting_id") == planting and eligible(r)),
                             key=lambda r: r["primary_acquisition_date"], default=None)
                message = record_observation(workspace, planting, current, latest, threshold, margin)
                if message:
                    totals["alerts"] += 1
                    totals["errors"] += len(deliver(workspace, message))
            except Exception:
                logging.exception("Could not process a saved planting")
                totals["errors"] += 1
    return totals
