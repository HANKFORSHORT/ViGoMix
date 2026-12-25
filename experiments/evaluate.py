"""Evaluate predicted probabilities against the official held-out split."""
import argparse
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def evaluate(gold, predictions, labels):
    reader = csv.DictReader(predictions)
    if reader.fieldnames != ["id"] + labels:
        raise ValueError("Expected id followed by the labels in config.json order")
    seen = set()
    tp = dict.fromkeys(labels, 0)
    support = tp.copy()
    predicted = tp.copy()
    examples = []
    for row in reader:
        key = row["id"]
        if key not in gold or key in seen or None in row:
            raise ValueError("Extra, duplicate or malformed prediction")
        seen.add(key)
        values = {name: float(row[name]) for name in labels}
        if not all(0 <= x <= 1 for x in values.values()):
            raise ValueError("Expected finite probabilities in [0,1]")
        chosen = {name for name, p in values.items() if p >= 0.5}
        actual = gold[key]
        for name in actual:
            support[name] += 1
        for name in chosen:
            predicted[name] += 1
        for name in actual & chosen:
            tp[name] += 1
        examples.append(2 * len(actual & chosen) / (len(actual) + len(chosen)))
    if seen != gold.keys() or not seen:
        raise ValueError("Predictions must cover every test ID")
    f1 = {l: 2 * tp[l] / max(1, support[l] + predicted[l]) for l in labels}
    return {"macro_f1": round(100 * sum(f1.values()) / len(labels), 2),
            "weighted_f1": round(100 * sum(f1[l] * support[l] for l in labels) / sum(support.values()), 2),
            "example_f1": round(100 * math.fsum(examples) / len(examples), 2)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    with (ROOT / "data/test.csv").open(encoding="utf-8", newline="") as f:
        gold = {r["id"]: set(r["labels"].split(";")) for r in csv.DictReader(f)}
    labels = json.loads((ROOT / "experiments/config.json").read_text())["labels"]
    with args.predictions.open(encoding="utf-8-sig", newline="") as f:
        print(json.dumps(evaluate(gold, f, labels), indent=2))
