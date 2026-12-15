"""
Tiny JSON-file "database" so past runs are browsable across a Streamlit
refresh (Streamlit's own session_state is wiped on reload). Good enough
for a single-user student project; swap for a real DB for multi-user use.
"""
import json
import os

from utils.accounts import private_directory
from datetime import datetime

DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
HISTORY_PATH = os.path.join(DEFAULT_DATA_DIR, "history.json")
MAX_ENTRIES = 50


def get_data_dir() -> str:
    env_dir = os.getenv("AGRISENSE_DATA_DIR", "").strip()
    return private_directory(env_dir or DEFAULT_DATA_DIR)


def get_history_path() -> str:
    if "AGRISENSE_ACCOUNTS_FILE" in os.environ:
        return os.path.join(get_data_dir(), "history.json")
    env_hist = os.getenv("AGRISENSE_HISTORY_PATH", "").strip()
    if env_hist:
        return env_hist
    env_dir = os.getenv("AGRISENSE_DATA_DIR", "").strip()
    if env_dir:
        return os.path.join(env_dir, "history.json")
    return HISTORY_PATH


def load_history() -> list[dict]:
    path = get_history_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_run(record: dict) -> list[dict]:
    """Appends a run summary (small dict of primitives only — no numpy
    arrays) to history.json, capped at MAX_ENTRIES, newest first."""
    path = get_history_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    history = load_history()
    record = {**record, "saved_at": datetime.now().isoformat(timespec="seconds")}
    history.insert(0, record)
    history = history[:MAX_ENTRIES]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)
    return history
