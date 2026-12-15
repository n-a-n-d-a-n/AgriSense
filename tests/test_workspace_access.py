"""Access boundaries for local workspaces and optional shared mode."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from api.main import app
from utils.accounts import account_scope
from utils.alerts import record_observation, workspace_digest
from utils.field_store import save_assessment_to_workspace
from utils.history import get_data_dir, save_run
from utils.shared_records import share_record, shared_record


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps({owner: hashlib.sha256(f"test-{owner}".encode()).hexdigest()
                                for owner in ("one", "two")}))
    monkeypatch.setenv("AGRISENSE_ACCOUNTS_FILE", str(path))
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path / "saved"))
    return path


def test_shared_api_scopes_same_workspace_per_owner(accounts):
    client = TestClient(app)
    for path in ("/fields", "/alerts"):
        assert client.get(path, headers={"X-Workspace-Key": "common"}).status_code == 401
    for path in ("/plan", "/monitor"):
        assert client.post(path, json={}, headers={"Authorization": "Bearer invalid"}).status_code == 401

    with account_scope("one"):
        path = Path(get_data_dir()) / "workspaces" / f"ws_{workspace_digest('common')}.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"schema_version": 1, "workspace_hash": workspace_digest("common"),
                                    "plantings": {"p1": {"field_id": "private"}}, "assessments": []}))
        current = {
            "execution_mode": "live", "is_synthetic_imagery": False, "imagery_status": "accepted",
            "primary_acquisition_date": "2026-10-01", "primary_scene_id": "scene", "risk_level": "high",
        }
        previous = current | {"risk_level": "low", "primary_acquisition_date": "2026-09-29",
                              "primary_scene_id": "previous"}
        assert record_observation(workspace_digest("common"), "p1", current, previous, "high", .15)
        token = share_record({"field_id": "private"}, "https://example.org").split("record=")[1]
        assert shared_record(token)["field_id"] == "private"
    with account_scope("two"):
        assert shared_record(token) is None

    for owner in ("one", "two", "one"):
        headers = {"Authorization": f"Bearer test-{owner}", "X-Workspace-Key": "common"}
        for route in ("/fields", "/alerts"):
            response = client.get(route, headers=headers)
            assert response.status_code == 200
            assert len(response.json()) == (1 if owner == "one" else 0)
    with pytest.raises(PermissionError):
        get_data_dir()


@pytest.mark.parametrize("bad", ["", "{}", "null", '{"user":"plaintext"}', '[]'])
def test_bad_account_file_never_enables_local_mode(accounts, bad):
    accounts.write_text(bad)
    assert TestClient(app).get("/fields", headers={"X-Workspace-Key": "sample"}).status_code == 503


def test_login_signout_and_revocation(accounts):
    page = AppTest.from_file("../app.py", default_timeout=30)
    page.query_params["view"] = "fields"
    page.run()
    assert not page.exception and not page.radio

    def login():
        page.text_input[0].set_value("test-one")
        next(btn for btn in page.button if btn.label == "Sign in").click().run()
        assert not page.exception and page.session_state["_account"][0] == "one"

    login()
    page.button(key="btn_new_ws").click().run()
    assert page.session_state["active_workspace_key"] and "ws" not in page.query_params
    page.button(key="sign_out").click().run()
    assert not page.exception and "active_workspace_key" not in page.session_state
    login()
    accounts.write_text(json.dumps({"two": hashlib.sha256(b"test-two").hexdigest()}))
    page.run()
    assert not page.exception and "_account" not in page.session_state and not page.radio


def test_history_switch_close_and_operator_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "operator-test")
    save_run({"diagnosis": "legacy-history"})
    save_assessment_to_workspace("first", {"diagnosis": "private-history", "field_id": "FLD-test"})
    page = AppTest.from_file("../app.py", default_timeout=30)
    page.query_params["view"] = "fields"
    page.run()

    def visible_history():
        assert not page.exception
        assert not any(t.value == "operator-test" for t in page.text_input)
        assert not any("legacy-history" in m.value for m in page.markdown)
        return any("private-history" in m.value for m in page.markdown)

    assert not visible_history()
    for key in ("first", "second", "first"):
        page.text_input(key="myfields_ws_input").set_value(key)
        page.button(key="btn_open_ws").click().run()
        assert visible_history() == (key == "first")
        assert "ws" not in page.query_params
    page.session_state["last_results"] = ["private"]
    page.session_state["planting_records"] = {"private": {}}
    page.button(key="btn_close_ws").click().run()
    assert not visible_history()
    assert "last_results" not in page.session_state and "planting_records" not in page.session_state
