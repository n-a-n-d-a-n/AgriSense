import json
from utils.ml_crop_classifier import demo_rows, model_prediction, train
from scripts.train_crop_classifier import read_rows


def test_model_roundtrip_and_synthetic_live_boundary(tmp_path, monkeypatch):
    model = train(demo_rows(), "synthetic demo")
    assert model["metrics"]["test_samples"] == 75
    path = tmp_path / "forest.json"
    path.write_text(json.dumps(model))
    monkeypatch.setenv("AGRISENSE_CROP_MODEL", str(path))
    monkeypatch.setenv("AGRISENSE_CROP_CLASSIFIER", "random_forest")
    assert model_prediction([.55, .65, .72, .68], None, None, True)[0]["sugarcane"] > .5
    assert model_prediction([.55, .65, .72, .68], None, None, False) is None
    path.unlink()
    assert model_prediction([.55, .65, .72, .68], None, None, True) is None


def test_labeled_geojson_features(tmp_path):
    path = tmp_path / "plots.geojson"
    path.write_text(json.dumps({"features": [{"properties": demo_rows()[0]}]}))
    assert read_rows(path)[0]["crop"] == "sugarcane"
