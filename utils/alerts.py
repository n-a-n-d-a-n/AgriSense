"""Private alert inbox and crossing detection. Only accepted live scenes qualify."""
import hashlib
import json
import math
import os
import smtplib
import sqlite3
from contextlib import closing
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import requests

from agents.report_validator import validate_report
from utils.field_store import normalize_workspace_key
from utils.history import get_data_dir

RANK = {"low": 0, "medium": 1, "high": 2}


def workspace_digest(key):
    normalized = normalize_workspace_key(key)
    return hashlib.sha256(normalized.encode()).hexdigest()[:16] if normalized else None


def _connect():
    folder = Path(get_data_dir())
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "alerts.sqlite3", timeout=15)
    db.execute("""CREATE TABLE IF NOT EXISTS readings (
        workspace TEXT, planting TEXT, day TEXT, payload TEXT, message TEXT,
        PRIMARY KEY(workspace, planting, day))""")
    return db


def eligible(reading):
    return (reading.get("execution_mode") == "live" and
            reading.get("is_synthetic_imagery") is False and
            reading.get("imagery_status") == "accepted" and
            bool(reading.get("primary_acquisition_date") and reading.get("primary_scene_id")))


def crossing_reasons(previous, current, threshold, margin):
    if threshold not in RANK or not math.isfinite(margin) or margin <= 0:
        raise ValueError("Set a risk threshold (low/medium/high) and a positive finite NDVI margin.")
    if not eligible(current):
        return []
    prev = previous if previous and eligible(previous) else {}
    old, new = prev.get("risk_level"), current.get("risk_level")
    reasons = []
    if old in RANK and new in RANK and RANK[old] < RANK[threshold] <= RANK[new]:
        reasons.append("risk")

    def below(record):
        delta = record.get("ndvi_anomaly")
        return (record.get("baseline_status") == "historical_actual" and
                isinstance(delta, (int, float)) and math.isfinite(delta) and delta <= -margin)
    if below(current) and not below(prev):
        reasons.append("baseline")
    return reasons


def record_observation(workspace, planting, current, stored, threshold, margin):
    """Commit a dated observation and its optional alert together; ignore replays."""
    if not eligible(current):
        return None
    day = date.fromisoformat(current["primary_acquisition_date"][:10]).isoformat()
    with closing(_connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT payload FROM readings WHERE workspace=? AND planting=? ORDER BY day DESC LIMIT 1",
                          (workspace, planting)).fetchone()
        candidates = [item for item in (stored, json.loads(last[0]) if last else None) if item and eligible(item)]
        previous = max(candidates, key=lambda r: r["primary_acquisition_date"], default=None)
        if previous and previous["primary_acquisition_date"][:10] >= day:
            return None
        reasons = crossing_reasons(previous, current, threshold, margin)
        message = None
        if reasons:
            parts = [f"Field observation on {day}."]
            if "risk" in reasons:
                parts.append(f"The observed risk indicator crossed the {threshold} threshold.")
            if "baseline" in reasons:
                parts.append(f"NDVI was at least {margin:g} below the seasonal baseline.")
            parts.append("Check the parcel by field inspection; these observations do not establish a cause.")
            message = " ".join(parts)
            if not validate_report(message, {})["is_valid"]:
                raise ValueError("Alert wording failed scientific validation.")
        db.execute("INSERT INTO readings VALUES (?, ?, ?, ?, ?)",
                   (workspace, planting, day, json.dumps(current, allow_nan=False), message))
    return message


def list_alerts(key):
    digest = workspace_digest(key)
    if not digest or not (Path(get_data_dir()) / "alerts.sqlite3").is_file():
        return []
    with closing(_connect()) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(
            "SELECT planting, day, message FROM readings WHERE workspace=? AND message IS NOT NULL ORDER BY day DESC",
            (digest,))]


def deliver(workspace, message):
    """External delivery is explicitly bound to one configured workspace."""
    env = os.environ
    if workspace != workspace_digest(env.get("ALERT_WORKSPACE_KEY")):
        return []
    failures = []
    if all(env.get(k) for k in ("SMTP_HOST", "SMTP_FROM", "SMTP_TO")):
        try:
            mail = EmailMessage()
            mail["Subject"], mail["From"], mail["To"] = "AgriSense field observation", env["SMTP_FROM"], env["SMTP_TO"]
            mail.set_content(message)
            with smtplib.SMTP(env["SMTP_HOST"], int(env.get("SMTP_PORT") or 587), timeout=15) as smtp:
                smtp.starttls()
                if env.get("SMTP_USER"):
                    smtp.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
                smtp.send_message(mail)
        except (ValueError, OSError, smtplib.SMTPException, KeyError):
            failures.append("SMTP")
    if all(env.get(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "TWILIO_TO_NUMBER")):
        sid = env["TWILIO_ACCOUNT_SID"]
        try:
            response = requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                                     auth=(sid, env["TWILIO_AUTH_TOKEN"]), timeout=15,
                                     data={"From": env["TWILIO_FROM_NUMBER"], "To": env["TWILIO_TO_NUMBER"], "Body": message})
            response.raise_for_status()
        except requests.RequestException:
            failures.append("Twilio")
    return failures
