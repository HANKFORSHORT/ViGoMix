"""Check the schemas, split membership and label intersections. No scoring."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = json.loads((ROOT / "experiments/config.json").read_text())["labels"]


def labels(cell):
    result = frozenset(cell.split(";"))
    if not result.issubset(LABELS):
        raise ValueError("Unrecognized label")
    return result


def load(path, header, size):
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != header.split(","):
            raise ValueError(f"Unexpected columns in {path}")
        rows = {}
        for row in reader:
            key = row["id"]
            names = labels(row["labels"])
            if not key or key in rows or None in row or not names or len(names) != len(row["labels"].split(";")):
                raise ValueError(f"Invalid row in {path}")
            if "neutral" in names and len(names) > 1:
                raise ValueError("Neutral must stand alone")
            if "cmi" in row and not (0 <= float(row["cmi"]) <= 50 and 0 <= float(row["spf"]) <= 1):
                raise ValueError("Invalid CMI or SPF")
            rows[key] = row
    if len(rows) != size:
        raise ValueError(f"Unexpected size for {path}")
    return rows


def verify():
    final = {}
    for split, n in (("train", 9877), ("dev", 1273), ("test", 1277)):
        part = load(f"data/{split}.csv", "id,labels,cmi,spf", n)
        if final.keys() & part.keys():
            raise ValueError("Splits must be disjoint")
        final.update(part)
    a, b = [load(f"annotations/annotator_{k}.csv", "id,labels", len(final)) for k in "AB"]
    if a.keys() != b.keys() or a.keys() != final.keys():
        raise ValueError("ID sets differ")
    shared = 0
    for key in final:
        overlap = labels(a[key]["labels"]) & labels(b[key]["labels"])
        if overlap:
            shared += 1
            if labels(final[key]["labels"]) != overlap:
                raise ValueError(f"Final labels differ from the intersection for {key}")
    third = len(final) - shared
    info = json.loads((ROOT / "results/agreement.json").read_text())["final_labeling"]
    if shared != info["shared_label_kept_intersection"] or third != info["judged_by_third_person"]:
        raise ValueError("Unexpected adjudication counts")
    return {"records": len(final), "shared": shared, "adjudicated": third}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
