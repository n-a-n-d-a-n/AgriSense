"""Explicit read-only snapshots: QR recipients never receive a private workspace key."""
import json
from pathlib import Path
import re
import secrets
from urllib.parse import urlencode, urlsplit, urlunsplit

from utils.history import get_data_dir


def share_record(record, base_url):
    url = urlsplit(base_url)
    if url.scheme not in {"http", "https"} or not url.hostname:
        raise ValueError("A reachable HTTP(S) app URL is required.")
    token = secrets.token_urlsafe(24)
    folder = Path(get_data_dir()) / "shared"
    folder.mkdir(parents=True, exist_ok=True)
    public = {k: record.get(k) for k in ("field_id", "planting_id", "actual_crop", "actual_sowing_date", "district", "area_ha")}
    (folder / f"{token}.json").write_text(json.dumps(public), encoding="utf-8")
    return urlunsplit((url.scheme, url.netloc, url.path, urlencode({"record": token}), ""))


def shared_record(token):
    if not re.fullmatch(r"[\w-]{32}", token or "", re.ASCII):
        return None
    path = Path(get_data_dir()) / "shared" / f"{token}.json"
    return json.loads(path.read_text()) if path.is_file() else None
