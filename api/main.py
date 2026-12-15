"""ASGI entry point: uvicorn api.main:app. Workspace keys travel in request headers."""
from datetime import date
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from fastapi.security import HTTPBearer
from fastapi.responses import JSONResponse
from utils.storage import StorageError, check_storage
from utils.accounts import AccountConfigError, account_scope, authenticate, configured_accounts

from agents.graph import run_pipeline
from agents.planning_graph import run_planning_graph
from utils.alerts import list_alerts
from utils.field_store import list_saved_plantings, normalize_workspace_key
from utils.geo import validate_polygon
from utils.planting import build_monitoring_summary


async def account(credentials=Depends(HTTPBearer(auto_error=False))):
    try:
        accounts = configured_accounts()
    except AccountConfigError:
        raise HTTPException(503, "Account configuration unavailable.") from None
    owner = None
    if accounts is not None:
        owner = authenticate(accounts, credentials.credentials if credentials else None)
        if not owner:
            raise HTTPException(401, "Account access token required.", headers={"WWW-Authenticate": "Bearer"})
    with account_scope(owner):
        yield


app = FastAPI(title="AgriSense", version="0.9.0", dependencies=[Depends(account)])


@app.exception_handler(StorageError)
async def storage_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Workspace storage unavailable."})


@app.get("/ready")
def ready():
    check_storage()
    return {"status": "ready"}


class PlanRequest(BaseModel):
    polygon_geojson: dict
    sowing_date: date
    target_season: Literal["rabi", "kharif"] = "rabi"
    irrigation: Literal["unknown", "rainfed", "assured_irrigation"] = "unknown"
    varieties: dict[str, str] = Field(default_factory=dict)


class MonitorRequest(BaseModel):
    polygon_geojson: dict
    date_start: date
    date_end: date
    provider: Literal["earth_search", "sentinel_hub", "demo"] = "earth_search"
    fetch_seasonal_series: bool = False


def workspace(x_workspace_key: str | None = Header(default=None)):
    key = normalize_workspace_key(x_workspace_key)
    if not key:
        raise HTTPException(401, "A private X-Workspace-Key header is required.")
    return key


@app.post("/plan")
def plan(request: PlanRequest):
    return run_planning_graph(**request.model_dump(), use_llm=False)


@app.post("/monitor")
def monitor(request: MonitorRequest):
    valid, reason = validate_polygon(request.polygon_geojson)
    if not valid or request.date_end < request.date_start:
        raise HTTPException(422, reason if not valid else "End date precedes start date.")
    result = run_pipeline(request.polygon_geojson, request.date_start, request.date_end,
                          imagery_provider=request.provider if request.provider != "demo" else "earth_search",
                          force_mock=request.provider == "demo", fetch_seasonal_series=request.fetch_seasonal_series)
    if result.get("error"):
        raise HTTPException(503, "Monitoring unavailable for this request.")
    return {"summary": build_monitoring_summary(result), "report": result.get("report_markdown"),
            "execution_mode": (result.get("provenance") or {}).get("execution_mode"),
            "risk_level": result.get("risk_level"), "imagery_status": result.get("imagery_status"),
            "validation": result.get("report_validation")}


@app.get("/fields")
def fields(key: str = Depends(workspace)):
    return list_saved_plantings(key)


@app.get("/alerts")
def alerts(key: str = Depends(workspace)):
    return list_alerts(key)
