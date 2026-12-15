"""Transactional planting and assessment documents, scoped by operator account."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile

from filelock import FileLock, Timeout
import psycopg
from psycopg.types.json import Jsonb

from utils.accounts import private_directory
from utils.history import get_data_dir


class StorageError(RuntimeError):
    """Safe message for clients. Never include connection strings or field data."""


def postgres_enabled():
    return "AGRISENSE_DATABASE_URL" in os.environ


def owner():
    # Uses the same stable account namespace as the file backend, independent of mount point.
    return Path(private_directory("")).name or "local"


@contextmanager
def database():
    uri = os.environ.get("AGRISENSE_DATABASE_URL", "").strip()
    if not uri.startswith(("postgres://", "postgresql://")):
        raise StorageError("PostgreSQL connection is not configured correctly.")
    try:
        with psycopg.connect(uri, connect_timeout=5, options="-c statement_timeout=15000") as db:
            yield db
    except psycopg.Error:
        raise StorageError("PostgreSQL unavailable or not initialized.") from None


def initialize():
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS agrisense_workspaces (
            owner_id text NOT NULL, workspace text NOT NULL,
            payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (owner_id, workspace))""")


def check_storage():
    if postgres_enabled():
        with database() as db:
            db.execute("SELECT owner_id, workspace, payload FROM agrisense_workspaces LIMIT 0")
    else:
        folder = Path(get_data_dir())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
        except OSError:
            raise StorageError("Storage directory unavailable.") from None


def _empty(digest):
    return {"schema_version": 1, "workspace_hash": digest, "plantings": {}, "assessments": []}


def _validate(document, digest):
    if (not isinstance(document, dict) or document.get("schema_version") != 1
            or document.get("workspace_hash") != digest
            or not isinstance(document.get("plantings"), dict)
            or not isinstance(document.get("assessments"), list)
            or not all(isinstance(r, dict) for r in document["plantings"].values())
            or not all(isinstance(r, dict) for r in document["assessments"])):
        raise StorageError("Invalid workspace. Check your backup before continuing.")
    return document


def _read(path, digest):
    try:
        return _validate(json.loads(Path(path).read_text(encoding="utf-8")), digest)
    except FileNotFoundError:
        return _empty(digest)
    except (ValueError, OSError):
        raise StorageError("Workspace unavailable. Original file preserved.") from None


def _get(db, digest):
    row = db.execute("SELECT payload FROM agrisense_workspaces WHERE owner_id=%s AND workspace=%s",
                     (owner(), digest)).fetchone()
    return _validate(row[0], digest) if row else None


def read_workspace(path, digest):
    if not postgres_enabled():
        return _read(path, digest)
    with database() as db:
        return _get(db, digest) or _empty(digest)


@contextmanager
def edit_workspace(path, digest):
    """Lock before reading, including the first write. Exceptions roll back."""
    if postgres_enabled():
        with database() as db:
            who = owner()
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (who + "/" + digest,))
            doc = _get(db, digest) or _empty(digest)
            yield doc
            db.execute("""INSERT INTO agrisense_workspaces(owner_id,workspace,payload)
                VALUES (%s,%s,%s) ON CONFLICT(owner_id,workspace) DO UPDATE
                SET payload=excluded.payload, updated_at=now()""", (who, digest, Jsonb(_validate(doc, digest))))
        return
    folder = Path(path).parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock", timeout=10):
            doc = _read(path, digest)
            yield doc
            with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as tmp:
                try:
                    json.dump(_validate(doc, digest), tmp, allow_nan=False)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    tmp.close()
                    os.replace(tmp.name, path)
                finally:
                    tmp.close()
                    Path(tmp.name).unlink(missing_ok=True)
    except (OSError, Timeout):
        raise StorageError("Workspace write failed. Retry after checking local storage.") from None


def local_documents():
    for path in sorted((Path(get_data_dir()) / "workspaces").glob("ws_*.json")):
        digest = path.stem[3:]
        if not re.fullmatch("[0-9a-f]{16}", digest):
            raise StorageError("Unexpected workspace filename.")
        yield digest, _read(path, digest)


def documents():
    if not postgres_enabled():
        yield from local_documents()
        return
    with database() as db:
        rows = db.execute("SELECT workspace,payload FROM agrisense_workspaces WHERE owner_id=%s",
                          (owner(),)).fetchall()
    for digest, document in rows:
        yield digest, _validate(document, digest)


def migrate(apply=False):
    """All-or-nothing copy for a single owner. Run with local writers stopped."""
    counts = {"new": 0, "unchanged": 0}
    with database() as db:
        who = owner()
        for digest, doc in local_documents():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (who + "/" + digest,))
            existing = _get(db, digest)
            if existing is not None:
                if existing != doc:
                    raise StorageError("Conflicting workspace. No data copied.")
                counts["unchanged"] += 1
            else:
                counts["new"] += 1
                if apply:
                    db.execute("INSERT INTO agrisense_workspaces(owner_id,workspace,payload) VALUES (%s,%s,%s)",
                               (who, digest, Jsonb(doc)))
    return counts
