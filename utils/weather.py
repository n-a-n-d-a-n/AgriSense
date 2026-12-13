"""
Fetches recent rainfall/temperature for a point using Open-Meteo's free
archive API — no API key required, so this works in both mock and live
modes for the rest of the pipeline.
"""
import math
from agents.report_validator import validate_report
import requests
from datetime import date, timedelta, datetime, timezone


def get_forecast(lat, lon):
    """Return exactly seven consecutive dated precipitation forecasts, or no forecast."""
    try:
        resp = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata",
            "forecast_days": 7, "daily": "precipitation_sum"}, timeout=6)
        resp.raise_for_status()
        data = resp.json()["daily"]
        dates, amounts = data["time"], data["precipitation_sum"]
        if len(dates) != 7 or len(amounts) != 7:
            return []
        first = date.fromisoformat(dates[0])
        rows = []
        for i, (day, mm) in enumerate(zip(dates, amounts)):
            if date.fromisoformat(day) != first + timedelta(days=i) or not math.isfinite(mm) or mm < 0:
                return []
            rows.append({"date": day, "forecast_mm": float(mm)})
        return rows
    except (requests.RequestException, KeyError, ValueError, TypeError):
        return []


def forecast_notice(rows, sowing_date):
    for row in rows:
        if abs((date.fromisoformat(row["date"]) - sowing_date).days) <= 1 and row["forecast_mm"] >= 25:
            text = (f"Open-Meteo forecasts {row['forecast_mm']:g} mm of precipitation on {row['date']}, "
                    "near the planned sowing date. Verify local conditions by field inspection.")
            return text if validate_report(text, {})["is_valid"] else None
    return None


def get_recent_weather(lat: float, lon: float, end: date, days: int = 14) -> dict:
    days = max(1, days)
    # Open-Meteo includes both start_date and end_date in the returned series.
    # To obtain exactly `days` daily observations ending on `end`, subtract (days - 1).
    start = end - timedelta(days=days - 1)
    retrieval_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = (
        "https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={lat}&longitude={lon}"
        f"&start_date={start.isoformat()}&end_date={end.isoformat()}"
        "&daily=precipitation_sum,temperature_2m_max,temperature_2m_min"
        "&timezone=Asia%2FKolkata"
    )
    base_meta = {
        "days": days,
        "latitude": lat,
        "longitude": lon,
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "retrieval_timestamp": retrieval_time,
    }
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if not isinstance(data, dict):
            return {
                **base_meta,
                "total_rainfall_mm": None,
                "observations_count": 0,
                "source": "unavailable (malformed response format)",
            }

        daily = data.get("daily")
        if not isinstance(daily, dict):
            return {
                **base_meta,
                "total_rainfall_mm": None,
                "observations_count": 0,
                "source": "unavailable (missing daily block in response)",
            }

        precip = daily.get("precipitation_sum")
        if not isinstance(precip, list) or len(precip) == 0:
            return {
                **base_meta,
                "total_rainfall_mm": None,
                "observations_count": 0,
                "source": "unavailable (empty precipitation observation window)",
            }

        time_dates = daily.get("time", [])

        # Validate date array alignment, uniqueness, and contiguity if present
        if isinstance(time_dates, list) and len(time_dates) > 0:
            if len(time_dates) != len(precip):
                return {
                    **base_meta,
                    "total_rainfall_mm": None,
                    "observations_count": 0,
                    "daily_dates": time_dates,
                    "source": "unavailable (misaligned date and precipitation arrays in response)",
                }
            if len(set(time_dates)) != len(time_dates):
                return {
                    **base_meta,
                    "total_rainfall_mm": None,
                    "observations_count": 0,
                    "daily_dates": time_dates,
                    "source": "unavailable (duplicate dates in weather response)",
                }
            try:
                parsed_dates = [date.fromisoformat(d) for d in time_dates]
                for i in range(1, len(parsed_dates)):
                    if (parsed_dates[i] - parsed_dates[i - 1]).days != 1:
                        return {
                            **base_meta,
                            "total_rainfall_mm": None,
                            "observations_count": 0,
                            "daily_dates": time_dates,
                            "source": "unavailable (non-contiguous dates in weather response)",
                        }
            except (ValueError, TypeError):
                return {
                    **base_meta,
                    "total_rainfall_mm": None,
                    "observations_count": 0,
                    "daily_dates": time_dates,
                    "source": "unavailable (malformed date format in weather response)",
                }

        valid_precip = [
            float(p)
            for p in precip
            if isinstance(p, (int, float))
            and not isinstance(p, bool)
            and math.isfinite(p)
            and p >= 0.0
        ]

        if len(valid_precip) == 0:
            return {
                **base_meta,
                "total_rainfall_mm": None,
                "observations_count": 0,
                "daily_dates": time_dates if isinstance(time_dates, list) else [],
                "daily_precipitation": [],
                "source": "unavailable (no valid numeric observations)",
            }

        # If zero rainfall is calculated, we must ensure the observation window is complete
        # to distinguish genuine zero precipitation from missing/absent records.
        if sum(valid_precip) == 0.0 and len(valid_precip) < days:
            return {
                **base_meta,
                "total_rainfall_mm": None,
                "observations_count": len(valid_precip),
                "daily_dates": time_dates if isinstance(time_dates, list) else [],
                "daily_precipitation": valid_precip,
                "is_complete": False,
                "is_partial": True,
                "source": f"unavailable (incomplete data: {len(valid_precip)} of {days} days observed, cannot confirm zero rainfall)",
            }

        is_complete = len(valid_precip) == days
        return {
            **base_meta,
            "total_rainfall_mm": round(float(sum(valid_precip)), 1),
            "observations_count": len(valid_precip),
            "daily_dates": time_dates if isinstance(time_dates, list) else [],
            "daily_precipitation": valid_precip,
            "is_complete": is_complete,
            "is_partial": not is_complete,
            "source": "open-meteo" if is_complete else f"open-meteo (partial: {len(valid_precip)} of {days} days observed)",
        }
    except Exception as e:
        # Weather fusion is a contextual enhancement, not a hard dependency — degrade
        # gracefully so the pipeline still completes without internet access.
        return {
            **base_meta,
            "total_rainfall_mm": None,
            "observations_count": 0,
            "source": f"unavailable ({e})",
        }
