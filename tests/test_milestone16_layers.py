from datetime import date
import numpy as np
import pytest

from agents.report_validator import validate_report
from ui.observation_layers import add_observation_layers
from utils.field_layers import anomaly_zones, ndvi_change
from utils.weather import forecast_notice, get_forecast


def test_common_grid_and_finite_pixel_overlap():
    a = np.array([[.1, .5], [np.nan, .5]])
    b = np.array([[.3, np.nan], [.8, .5]])
    np.testing.assert_allclose(ndvi_change(a, b), [[.2, np.nan], [np.nan, 0]], equal_nan=True)
    with pytest.raises(ValueError):
        ndvi_change(a, b[:1])
    assert np.isfinite(anomaly_zones(a)).sum() == 1
    assert callable(add_observation_layers)


def test_forecast_date_alignment_and_no_prescription(monkeypatch):
    from unittest.mock import Mock
    days = [f"2026-07-{i:02}" for i in range(1, 8)]
    response = Mock()
    response.json.return_value = {"daily": {"time": days, "precipitation_sum": [0, 30, 0, 0, 0, 0, 0]}}
    monkeypatch.setattr("utils.weather.requests.get", lambda *a, **k: response)
    rows = get_forecast(18, 74)
    assert len(rows) == 7
    assert validate_report(forecast_notice(rows, date(2026, 7, 3)), {})["is_valid"]
    assert forecast_notice(rows, date(2026, 8, 1)) is None
    days[3] = days[0]
    assert get_forecast(18, 74) == []
