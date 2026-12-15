from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from api.main import app
from utils.accounts import account_scope
from utils.field_store import (delete_saved_planting, list_saved_plantings,
                               list_workspace_assessments, save_assessment_to_workspace,
                               save_planting_to_workspace)
from utils.geo import point_radius_to_geojson
from utils.storage import StorageError, documents, initialize, migrate


def planting():
    return {"actual_crop": "Chickpea", "actual_sowing_date": "2026-10-24",
            "polygon_geojson": point_radius_to_geojson(18.15, 74.58, .1)}


def concurrent_writes(key, account=None):
    def worker(i):
        with account_scope(account):
            save_assessment_to_workspace(key, {"field_id": f"example-{i}"})
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(worker, range(16)))
    assert {r["field_id"] for r in list_workspace_assessments(key)} == {f"example-{i}" for i in range(16)}


def test_local_lock_and_corruption_protection(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGRISENSE_DATABASE_URL", raising=False)
    concurrent_writes("demo")
    path = next((tmp_path / "workspaces").glob("*.json"))
    path.write_text("incomplete")
    with pytest.raises(StorageError):
        save_assessment_to_workspace("demo", {"field_id": "another"})
    assert path.read_text() == "incomplete"
    client = TestClient(app)
    assert client.get("/fields", headers={"X-Workspace-Key": "demo"}).status_code == 503


def test_readiness_no_silent_fallback(tmp_path, monkeypatch):
    client = TestClient(app)
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGRISENSE_DATABASE_URL", raising=False)
    assert client.get("/ready").status_code == 200
    monkeypatch.setenv("AGRISENSE_DATABASE_URL", "bad-connection")
    result = client.get("/ready")
    assert result.status_code == 503 and "bad-connection" not in result.text
    with pytest.raises(StorageError):
        save_assessment_to_workspace("demo", {"field_id": "example"})
    assert not (tmp_path / "workspaces").exists()


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL")
def test_postgres_migration_isolation_and_locking(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGRISENSE_DATABASE_URL", raising=False)
    name = uuid4().hex
    with account_scope(name):
        saved, _ = save_planting_to_workspace("shared", planting())
        monkeypatch.setenv("AGRISENSE_DATABASE_URL", os.environ["TEST_DATABASE_URL"])
        initialize()
        initialize()
        assert migrate() == {"new": 1, "unchanged": 0}
        assert list_saved_plantings("shared") == []
        assert migrate(apply=True)["new"] == 1
        assert migrate(apply=True)["unchanged"] == 1
        assert list_saved_plantings("shared") == [saved]
        assert len(list(documents())) == 1
        with account_scope(uuid4().hex):
            assert list_saved_plantings("shared") == []
        concurrent_writes("shared", name)
        with pytest.raises(StorageError, match="Conflicting"):
            migrate(apply=True)
        assert len(list_workspace_assessments("shared")) == 16
        assert delete_saved_planting("shared", saved["planting_id"])
        assert not list_saved_plantings("shared")
        monkeypatch.delenv("AGRISENSE_DATABASE_URL")
        assert list_saved_plantings("shared") == [saved]
