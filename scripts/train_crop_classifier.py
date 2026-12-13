"""Train with `python -m scripts.train_crop_classifier [--input labels.csv]`."""
import argparse
import csv
import json
from pathlib import Path
from utils.ml_crop_classifier import demo_rows, train


def read_rows(path):
    if path.suffix.lower() in (".json", ".geojson"):
        return [feature["properties"] for feature in json.loads(path.read_text())["features"]]
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=Path("models/crop_forest.json"))
    args = parser.parse_args()
    model = train(read_rows(args.input) if args.input else demo_rows(),
                  "user-supplied labels" if args.input else "synthetic demo")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(model), encoding="utf-8")
    print(json.dumps(model["metrics"], indent=2))
