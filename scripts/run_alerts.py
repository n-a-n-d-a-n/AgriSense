"""Run with `python -m scripts.run_alerts` from the project root."""
import os

from agents.alert_agent import run_alerts
from utils.accounts import configured_accounts, account_scope


if __name__ == "__main__":
    accounts = configured_accounts()
    owner = os.getenv("ALERT_ACCOUNT") if accounts else None
    if accounts and owner not in accounts:
        raise SystemExit("Set ALERT_ACCOUNT to one configured owner for this job.")
    with account_scope(owner):
        totals = run_alerts()
    print(totals)
    raise SystemExit(bool(totals["errors"]))
