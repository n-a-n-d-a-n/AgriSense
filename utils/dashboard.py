"""
Pure formatting and provenance-status helpers for the Streamlit dashboard.

Kept separate from app.py's top-level Streamlit calls so both the dashboard
and unit/regression tests exercise the exact same formatting and status logic.
"""
import math
from typing import Any, Dict, List, Optional, Tuple

from utils.crops import CROP_DISPLAY_NAMES


def format_ndvi_anomaly(value: Any) -> str:
    """Format NDVI anomaly as signed two-decimal string, or 'N/A' if missing/non-finite."""
    if value is None or isinstance(value, bool):
        return "N/A"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "N/A"
    if not math.isfinite(num):
        return "N/A"
    if abs(num) < 1e-9:
        num = 0.0
    return f"{num:+.2f}"


def format_confidence(value: Any) -> str:
    """Format a 0-1 confidence/similarity score as percentage, or 'N/A' if missing/non-finite."""
    if value is None or isinstance(value, bool):
        return "N/A"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "N/A"
    if not math.isfinite(num):
        return "N/A"
    return f"{num:.0%}"


def describe_prerun_imagery_status(
    chosen_provider: str,
    force_mock: bool,
    has_sentinel_hub_creds: bool,
) -> Dict[str, Any]:
    """Describe the pre-run imagery provider selected in the UI without implying a fetch occurred."""
    if force_mock:
        return {
            "label": "Synthetic Raster (Mock Mode)",
            "message": (
                "Selected imagery source: **Synthetic Raster (Mock Mode)** — "
                "seeded demonstration rasters will be generated locally on run."
            ),
            "is_mock_selected": True,
        }
    if chosen_provider == "earth_search":
        return {
            "label": "AWS Earth Search (Sentinel-2 L2A)",
            "message": (
                "Selected imagery source: **AWS Earth Search (Copernicus Sentinel-2 L2A COGs, "
                "no credentials required)** — live satellite query runs when you click **Run analysis** (not yet fetched)."
            ),
            "is_mock_selected": False,
        }
    if has_sentinel_hub_creds:
        return {
            "label": "Sentinel Hub Process API (Sentinel-2 L2A)",
            "message": (
                "Selected imagery source: **Sentinel Hub Process API (Copernicus Sentinel-2 L2A, "
                "credentials configured)** — live satellite query runs when you click **Run analysis** (not yet fetched)."
            ),
            "is_mock_selected": False,
        }
    return {
        "label": "Sentinel Hub Process API (Credentials Missing)",
        "message": (
            "Selected imagery source: **Sentinel Hub Process API** — credentials missing; "
            "live requests will fail or fall back to synthetic mock imagery."
        ),
        "is_mock_selected": False,
    }


def describe_result_imagery_source(result: Dict[str, Any]) -> str:
    """Summarize the actual imagery source from a completed area result's provenance."""
    prov = result.get("provenance") or {}
    exec_mode = prov.get("execution_mode")
    is_synth = prov.get("is_synthetic_imagery")
    provider = str(prov.get("provider") or "")
    acq_date = prov.get("acquisition_date")
    date_short = str(acq_date).split("T")[0] if acq_date else ""

    if exec_mode == "live_fallback_to_mock":
        return "Live fallback -> Synthetic (Mock)"

    if exec_mode == "live" and is_synth is not True:
        prov_lower = provider.lower()
        if "earth search" in prov_lower:
            src = "Sentinel-2 (AWS Earth Search)"
        elif "sentinel hub" in prov_lower:
            src = "Sentinel-2 (Sentinel Hub)"
        elif provider:
            src = provider
        else:
            src = "Sentinel-2 (Live)"
        return f"{src} ({date_short})" if date_short else src

    if exec_mode == "mock" or is_synth is True:
        return "Synthetic (Mock Mode)"

    return "Unknown"


def build_comparison_rows(
    results: List[Tuple[str, Dict[str, Any]]],
    crop_display_names: Optional[Dict[str, str]] = None,
) -> List[Dict[str, str]]:
    """Build display-safe rows for the multi-area comparison table without mutating results."""
    names = crop_display_names or CROP_DISPLAY_NAMES
    rows: List[Dict[str, str]] = []
    for label, r in results:
        if not isinstance(r, dict) or r.get("error"):
            continue
        diag_raw = r.get("diagnosis")
        diagnosis = str(diag_raw).replace("_", " ").title() if diag_raw else "Unavailable"
        risk_raw = r.get("risk_level")
        risk = str(risk_raw).upper() if risk_raw else "—"
        crop_raw = r.get("crop_type")
        crop = names.get(crop_raw or "", "—")
        district = r.get("district") or "—"
        rows.append({
            "Area": label or "—",
            "Imagery source": describe_result_imagery_source(r),
            "Diagnosis": diagnosis,
            "Risk": risk,
            "Crop": crop,
            "Crop confidence": format_confidence(r.get("crop_confidence")),
            "District": district,
            "NDVI anomaly": format_ndvi_anomaly(r.get("ndvi_anomaly")),
        })
    return rows
