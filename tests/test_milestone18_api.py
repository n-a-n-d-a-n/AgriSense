from fastapi.testclient import TestClient
from api.main import app
from ui.evaluation import load_evaluation


def test_scoped_reads_and_invalid_monitor(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    client = TestClient(app)
    for path in ("/fields", "/alerts"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"X-Workspace-Key": "isolated"}).json() == []
    assert client.post("/monitor", json={"polygon_geojson": {}, "date_start": "2026-07-02",
                                         "date_end": "2026-07-01"}).status_code == 422


def test_api_plan_gap_and_evaluation_source():
    client = TestClient(app)
    result = client.post("/plan", json={"polygon_geojson": {}, "sowing_date": "2026-07-01", "target_season": "kharif"})
    assert result.status_code == 200 and not result.json()["in_pilot"]
    assert load_evaluation()["classifier_comparison"]["source"] == "synthetic demo"
