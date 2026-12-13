from agents.alert_agent import run_alerts
from agents.report_validator import validate_report
from utils.alerts import crossing_reasons, deliver, list_alerts, record_observation, workspace_digest


def observation(day, risk, **overrides):
    return dict(execution_mode="live", is_synthetic_imagery=False, imagery_status="accepted",
                primary_acquisition_date=day, primary_scene_id=day, risk_level=risk) | overrides


def test_crossing_dedupe_and_workspace_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    digest = workspace_digest("alpha")
    old = observation("2026-10-01", "medium")
    new = observation("2026-10-06", "high")
    message = record_observation(digest, "planting", new, old, "high", .15)
    assert validate_report(message, {})["is_valid"]
    assert record_observation(digest, "planting", new, old, "high", .15) is None
    assert record_observation(digest, "planting", observation("2026-10-11", "high"), old, "high", .15) is None
    assert len(list_alerts("alpha")) == 1 and list_alerts("bravo") == []


def test_baseline_and_synthetic_guard():
    current = observation("2026-10-06", "low", ndvi_anomaly=-.21, baseline_status="historical_actual")
    assert crossing_reasons(None, current, "high", .2) == ["baseline"]
    assert not crossing_reasons(current, current, "high", .2)
    assert not crossing_reasons(None, current | {"is_synthetic_imagery": True}, "high", .2)
    assert not crossing_reasons(None, current | {"baseline_status": "unavailable"}, "high", .2)


def test_no_fields_no_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ALERT_WORKSPACE_KEY", raising=False)
    assert deliver(workspace_digest("alpha"), "Field inspection advised.") == []
    assert run_alerts() == {"checked": 0, "alerts": 0, "errors": 0}
