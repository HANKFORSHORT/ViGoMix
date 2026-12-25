"""Combine two human label files and a separate set of adjudications."""
import argparse
import csv
from pathlib import Path
from verify import labels, LABELS


def load(path):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["id"]
            value = labels(row["labels"])
            if not key or key in result or not value or ("neutral" in value and len(value) > 1):
                raise ValueError(f"Invalid or duplicate record in {path}")
            result[key] = value
    return result


def combine(a, b, adjudications):
    if a.keys() != b.keys():
        raise ValueError("Annotator IDs must match")
    if adjudications.keys() != {k for k in a if not a[k] & b[k]}:
        raise ValueError("Supply adjudications exactly for the disjoint cases")
    return {i: a[i] & b[i] or adjudications[i] for i in a}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("a", "b", "adjudications", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    final = combine(load(args.a), load(args.b), load(args.adjudications))
    with args.output.open("x", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["id", "labels"])
        for key, value in final.items():
            writer.writerow([key, ";".join(x for x in LABELS if x in value)])
