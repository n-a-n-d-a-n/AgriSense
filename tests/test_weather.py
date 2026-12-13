"""
Unit tests for weather retrieval and parsing robustness.
Tests network failure, malformed responses, missing observations, and empty rainfall windows.
"""
from datetime import date
from unittest.mock import patch, MagicMock
import numpy as np

from utils.weather import get_recent_weather
from agents.reasoning_agent import reasoning_agent


def test_get_recent_weather_success():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 2.5, 0.0, 1.2, 0.0, 4.0, 0.0],
            "temperature_2m_max": [32.0, 31.0, 30.5, 29.0, 30.0, 28.5, 31.0],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=7)
        assert out["total_rainfall_mm"] == 7.7
        assert out["days"] == 7
        assert out["observations_count"] == 7
        assert out["source"] == "open-meteo"


def test_get_recent_weather_handles_network_timeout():
    with patch("requests.get", side_effect=Exception("Connection timed out")):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=7)
        assert out["total_rainfall_mm"] is None
        assert "unavailable" in out["source"]
        assert "Connection timed out" in out["source"]


def test_get_recent_weather_handles_malformed_non_dict_response():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = ["not", "a", "dict"]
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=7)
        assert out["total_rainfall_mm"] is None
        assert "malformed response format" in out["source"]


def test_get_recent_weather_handles_missing_daily_block():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"hourly": {}}
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=7)
        assert out["total_rainfall_mm"] is None
        assert "missing daily block" in out["source"]


def test_get_recent_weather_handles_empty_rainfall_window():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"daily": {"precipitation_sum": []}}
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=7)
        assert out["total_rainfall_mm"] is None
        assert "empty precipitation observation window" in out["source"]


def test_get_recent_weather_handles_non_numeric_values():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [None, "null", 3.5, None, 1.5]
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=5)
        assert out["total_rainfall_mm"] == 5.0
        assert out["observations_count"] == 2
        assert out["days"] == 5
        assert out["is_complete"] is False
        assert out["is_partial"] is True
        assert "partial: 2 of 5 days observed" in out["source"]


def test_partial_weather_report_and_reasoning_consumer_semantics():
    """Verify that partial weather data is never disguised as a complete multi-day total
    in downstream agent reasoning or in user-facing reports."""
    from agents.report_agent import _mock_report

    # 1. Partial positive rainfall: 2 of 5 days observed summing to 5.0 mm
    partial_weather = {
        "total_rainfall_mm": 5.0,
        "observations_count": 2,
        "days": 5,
        "window_start": "2026-09-11",
        "window_end": "2026-09-15",
        "is_complete": False,
        "is_partial": True,
        "source": "open-meteo (partial: 2 of 5 days observed)",
    }
    state = {
        "polygon_geojson": {
            "type": "Polygon",
            "coordinates": [[[76.0, 19.0], [76.1, 19.0], [76.1, 19.1], [76.0, 19.1], [76.0, 19.0]]],
        },
        "date_end": date(2026, 9, 15),
        "vision_classification": "water_stress",
        "vision_confidence": 0.82,
        "crop_type": "cotton",
        "recent_weather": partial_weather,
        "diagnosis": "Moisture Deficit Stress Pattern",
        "risk_level": "high",
        "diagnosis_reasoning": "",
    }

    # Verify reasoning agent distinguishes observed days from complete interval
    with patch("agents.reasoning_agent.get_recent_weather", return_value=partial_weather):
        reasoning_out = reasoning_agent(state)
        assert "across 2 of 5 observed days" in reasoning_out["diagnosis_reasoning"]
        assert "in the past 5 days" not in reasoning_out["diagnosis_reasoning"]

    # Verify report agent explicitly labels partial observation
    report = _mock_report({**state, **reasoning_out}, advisory_matches=[])
    assert "5.0 mm (partial: 2 of 5 days observed)" in report
    assert "5.0 mm over 5 days" not in report

    # 2. Incomplete zero-rainfall: 3 of 5 days observed with 0.0 mm
    # Must yield total_rainfall_mm is None and report Unavailable
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 0.0, 0.0],
            "time": ["2026-09-13", "2026-09-14", "2026-09-15"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        incomplete_zero = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=5)
        assert incomplete_zero["total_rainfall_mm"] is None
        assert incomplete_zero["is_partial"] is True
        assert incomplete_zero["is_complete"] is False
        assert "incomplete data: 3 of 5 days observed" in incomplete_zero["source"]

    zero_report = _mock_report({**state, "recent_weather": incomplete_zero}, advisory_matches=[])
    assert "Unavailable" in zero_report
    assert "0.0 mm" not in zero_report


def test_get_recent_weather_nan_and_inf_handling():
    """Confirms that NaN, Infinite, and negative values do not corrupt precipitation sums
    and cannot falsely confirm zero rainfall when an observation is invalid."""
    # 1. Zero rainfall cannot be confirmed if any observation in the window is NaN
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, float("nan"), 0.0]
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=3)
        assert out["total_rainfall_mm"] is None
        assert "incomplete data" in out["source"]
        assert out["observations_count"] == 2

    # 2. Positive rainfall correctly sums valid finite values, skipping NaN and Inf
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [3.5, float("nan"), float("inf"), -1.0, 1.5]
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=5)
        assert out["total_rainfall_mm"] == 5.0
        assert out["observations_count"] == 2

    # 3. All invalid/NaN/Inf yields None
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [float("nan"), float("inf"), "invalid"]
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=3)
        assert out["total_rainfall_mm"] is None
        assert "no valid numeric observations" in out["source"]


def test_get_recent_weather_date_precipitation_length_mismatch():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 1.0, 0.0],
            "time": ["2026-09-13", "2026-09-14"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=3)
        assert out["total_rainfall_mm"] is None
        assert "misaligned date and precipitation" in out["source"]


def test_get_recent_weather_duplicate_dates():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 1.0, 0.0],
            "time": ["2026-09-13", "2026-09-13", "2026-09-15"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=3)
        assert out["total_rainfall_mm"] is None
        assert "duplicate dates" in out["source"]


def test_get_recent_weather_non_contiguous_dates():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 1.0, 0.0],
            "time": ["2026-09-12", "2026-09-14", "2026-09-15"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=3)
        assert out["total_rainfall_mm"] is None
        assert "non-contiguous dates" in out["source"]


def test_get_recent_weather_malformed_dates():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "daily": {
            "precipitation_sum": [0.0, 1.0],
            "time": ["2026-09-14", "not-a-date"],
        }
    }
    with patch("requests.get", return_value=mock_resp):
        out = get_recent_weather(19.5, 76.5, date(2026, 9, 15), days=2)
        assert out["total_rainfall_mm"] is None
        assert "malformed date format" in out["source"]


def test_reasoning_agent_water_stress_with_unavailable_weather():
    """Water stress should be diagnosed correctly even when weather data is completely unavailable."""
    polygon = {
        "type": "Polygon",
        "coordinates": [[[76.0, 19.0], [76.1, 19.0], [76.1, 19.1], [76.0, 19.1], [76.0, 19.0]]],
    }
    state = {
        "polygon_geojson": polygon,
        "date_end": date(2026, 9, 15),
        "vision_classification": "water_stress",
        "vision_confidence": 0.82,
        "crop_type": "cotton",
    }
    with patch("agents.reasoning_agent.get_recent_weather", return_value={"total_rainfall_mm": None, "days": 14, "source": "unavailable"}):
        out = reasoning_agent(state)
        assert out["diagnosis"] == "Moisture Deficit Stress Pattern"
        assert out["risk_level"] == "high"
        assert "records were unavailable" in out["diagnosis_reasoning"]
