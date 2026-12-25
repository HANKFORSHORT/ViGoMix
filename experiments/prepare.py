"""Join an authorized, local id,text CSV to the official benchmark labels."""
import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare(path):
    labels = json.loads((ROOT / "experiments/config.json").read_text())["labels"]
    texts = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["id"]
            if key in texts or not row["text"].strip():
                raise ValueError("Duplicate ID or empty comment text")
            texts[key] = row["text"]
    rows = []
    for split in ("train", "dev", "test"):
        with (ROOT / f"data/{split}.csv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                key = row["id"]
                encoded = sorted(labels.index(x) for x in row["labels"].split(";"))
                rows.append([key, texts.get(key), json.dumps(encoded), "val" if split == "dev" else split])
    missing = sum(r[1] is None for r in rows)
    if missing:
        raise ValueError(f"{missing} comments unavailable. Cannot reproduce the complete official split.")
    dest = ROOT / "private/vigomix.csv"
    dest.parent.mkdir(exist_ok=True)
    with dest.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "text", "labels", "test1"])
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {dest}. Keep this file private.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("texts", type=Path)
    prepare(parser.parse_args().texts)
