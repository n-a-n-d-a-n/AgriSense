"""Optional four-stage classifier. JSON stores numeric tree nodes, not executable objects."""
import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from utils.crops import CROP_SIGNATURES, classify_ndvi_series

STAGES = [f"ndvi_{i}" for i in range(1, 5)]
FEATURES = STAGES + ["ndmi", "ndre"]
SIGNATURES = {k: v for k, v in CROP_SIGNATURES.items() if k not in {"fallow", "no_crop"}}


def demo_rows():
    rng = np.random.default_rng(725)
    return [{"crop": crop, **dict(zip(STAGES, np.clip(rng.normal(curve, .06), -1, 1)))}
            for crop, curve in SIGNATURES.items() for _ in range(60)]


def feature_row(row):
    values = [float(row[k]) for k in STAGES]
    for key in FEATURES[4:]:
        value = row.get(key)
        values.append(float(value) if value is not None and value != "" else -2.)
    if not all(np.isfinite(values)) or not all(-1 <= v <= 1 for v in values[:4]):
        raise ValueError("Four finite NDVI stages in [-1, 1] are required.")
    if not all(v == -2 or -1 <= v <= 1 for v in values[4:]):
        raise ValueError("Invalid NDMI or NDRE.")
    return values


def train(rows, source):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import accuracy_score, confusion_matrix
    from sklearn.model_selection import train_test_split

    x = np.array([feature_row(row) for row in rows])
    y = np.array([row["crop"] for row in rows])
    if len(set(y)) < 2 or set(y) - SIGNATURES.keys():
        raise ValueError("Supply at least two supported crop classes.")
    train_x, test_x, train_y, test_y = train_test_split(x, y, stratify=y, test_size=.25, random_state=42)
    forest = RandomForestClassifier(n_estimators=48, max_depth=8, random_state=42).fit(train_x, train_y)
    labels = sorted(SIGNATURES)
    predictions = {"random_forest": forest.predict(test_x),
                   "heuristic": [classify_ndvi_series(row[:4], SIGNATURES)[0] for row in test_x]}
    metrics = {"source": source, "test_samples": len(test_y), "labels": labels,
               "split": "stratified row holdout; not independent field validation"}
    for name, pred in predictions.items():
        metrics[name] = {"accuracy": float(accuracy_score(test_y, pred)),
                         "confusion_matrix": confusion_matrix(test_y, pred, labels=labels).tolist()}
    trees = []
    for estimator in forest.estimators_:
        tree = estimator.tree_
        values = tree.value[:, 0, :]
        trees.append({"left": tree.children_left.tolist(), "right": tree.children_right.tolist(),
                      "feature": tree.feature.tolist(), "threshold": tree.threshold.tolist(),
                      "votes": (values / values.sum(axis=1, keepdims=True)).tolist()})
    return {"features": FEATURES, "classes": forest.classes_.tolist(), "trees": trees, "metrics": metrics}


@lru_cache(maxsize=2)
def _load(path, modified):
    return json.loads(Path(path).read_text())


def model_prediction(series, ndmi, ndre, synthetic):
    if os.getenv("AGRISENSE_CROP_CLASSIFIER") != "random_forest":
        return None
    path = Path(os.getenv("AGRISENSE_CROP_MODEL") or "models/crop_forest.json")
    try:
        model = _load(str(path), path.stat().st_mtime_ns)
        if model["features"] != FEATURES or (not synthetic and model["metrics"]["source"] == "synthetic demo"):
            return None
        features = feature_row(dict(zip(STAGES, series)) | {"ndmi": ndmi, "ndre": ndre})
        votes = []
        for tree in model["trees"]:
            i = 0
            for _ in range(len(tree["left"])):
                if tree["left"][i] == -1:
                    votes.append(tree["votes"][i])
                    break
                branch = "left" if features[tree["feature"][i]] <= tree["threshold"][i] else "right"
                i = tree[branch][i]
        if not votes or len(votes) != len(model["trees"]):
            return None
        scores = dict(zip(model["classes"], np.mean(votes, axis=0).tolist()))
        if set(scores) - SIGNATURES.keys() or not all(0 <= v <= 1 for v in scores.values()):
            return None
        return scores, model["metrics"]["source"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
