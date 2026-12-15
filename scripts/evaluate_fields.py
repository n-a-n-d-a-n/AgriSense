"""Evaluate four-stage classifiers on explicitly separated, user-labelled parcels."""
import argparse
from datetime import date
import json
from pathlib import Path

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from scripts.train_crop_classifier import read_rows
from utils.crops import classify_ndvi_series
from utils.ml_crop_classifier import SIGNATURES, feature_row


def evaluate(training, holdout):
    """Only aggregate counts leave this function. A parcel is one independent test unit."""
    seen = set()

    def parse(rows):
        features, labels = [], []
        for i, row in enumerate(rows, 1):
            parcel = str(row.get("parcel_id") or "").strip().casefold()
            if not parcel or parcel in seen:
                raise ValueError(f"Missing, repeated or overlapping parcel at row {i}.")
            seen.add(parcel)
            if row.get("crop") not in SIGNATURES:
                raise ValueError(f"Unsupported crop at row {i}.")
            if not str(row.get("label_source") or "").strip():
                raise ValueError(f"Document the field label source at row {i}.")
            try:
                dates = [date.fromisoformat(row[f"date_{stage}"]) for stage in range(1, 5)]
                values = feature_row(row)
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"Invalid or missing dates or spectral values at row {i}.") from exc
            if dates != sorted(set(dates)):
                raise ValueError(f"Observation dates must increase at row {i}.")
            features.append(values)
            labels.append(row["crop"])
        if not labels:
            raise ValueError("Empty dataset.")
        return features, labels

    x, y = parse(training)
    test, actual = parse(holdout)
    if len(set(y)) < 2 or set(actual) - set(y):
        raise ValueError("Train on two or more classes and include every holdout crop.")
    forest = RandomForestClassifier(n_estimators=48, max_depth=8, random_state=42).fit(x, y)
    labels = sorted(SIGNATURES)
    results = {"scope": "User-supplied parcel holdout, classifier only", "labels": labels,
               "training_parcels": len(y), "holdout_parcels": len(actual),
               "support": {name: actual.count(name) for name in labels}}
    for method, predictions in {
        "random_forest": forest.predict(test),
        "heuristic": [classify_ndvi_series(row[:4], SIGNATURES)[0] for row in test],
    }.items():
        results[method] = {
            "accuracy": float(accuracy_score(actual, predictions)),
            "macro_f1_observed_classes": float(f1_score(actual, predictions, labels=sorted(set(actual)),
                                                       average="macro", zero_division=0)),
            "confusion_matrix": confusion_matrix(actual, predictions, labels=labels).tolist(),
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(evaluate(read_rows(args.train), read_rows(args.holdout)), indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
