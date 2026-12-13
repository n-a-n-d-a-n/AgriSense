"""Run with `python -m scripts.run_alerts` from the project root."""
from agents.alert_agent import run_alerts


if __name__ == "__main__":
    totals = run_alerts()
    print(totals)
    raise SystemExit(bool(totals["errors"]))
