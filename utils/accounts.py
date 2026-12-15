"""Optional operator-managed accounts for shared installations."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import hmac
import json
import os
from pathlib import Path
import re


_owner = ContextVar("agrisense_owner", default=None)


class AccountConfigError(Exception):
    """Reject requests when the configured account file cannot be used."""


def configured_accounts():
    filename = os.getenv("AGRISENSE_ACCOUNTS_FILE")
    if filename is None:
        return None  # Local, single-user mode only.
    try:
        accounts = json.loads(Path(filename).read_text(encoding="utf-8"))
        if (not isinstance(accounts, dict) or not accounts
                or any(not re.fullmatch(r"[a-z0-9_-]{1,48}", name)
                       or not isinstance(digest, str)
                       or not re.fullmatch(r"[0-9a-f]{64}", digest)
                       for name, digest in accounts.items())
                or len(set(accounts.values())) != len(accounts)):
            raise ValueError
        return accounts
    except (OSError, ValueError):
        raise AccountConfigError("Account configuration unavailable.") from None


def authenticate(accounts, token):
    if token:
        digest = hashlib.sha256(token.encode()).hexdigest()
        for name, expected in accounts.items():
            if hmac.compare_digest(digest, expected):
                return name
    return None


@contextmanager
def account_scope(name):
    """Keep concurrent Streamlit sessions and FastAPI requests independent."""
    reset = _owner.set(name)
    try:
        yield
    finally:
        _owner.reset(reset)


def private_directory(root):
    owner = _owner.get()
    if owner is None:
        if "AGRISENSE_ACCOUNTS_FILE" in os.environ:
            raise PermissionError("An authenticated account is required.")
        return root
    # Stable across token rotation. Never interpolate an account name in a path.
    return os.path.join(root, "accounts", hashlib.sha256(owner.encode()).hexdigest())
