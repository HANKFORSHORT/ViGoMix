"""Normalize every ViGoEmotions and ViGoMix comment with ViSoLex, once, before training (Scenario 3 of ViGoEmotions).

ViGoEmotions' Scenario 3 notebooks load texts that were normalized beforehand (corpus/s3_visolex_train-val-test.pkl,
not published) and then only lowercase them. This script makes the equivalent file for both corpora:
visolex_texts.csv with columns corpus, id, text. train.py --preprocess visolex reads it.

The checkpoint and its commit are pinned in config.json -> visolex. Loading it runs the repository's own model file
(visonorm_visobert_model.py, trust_remote_code); that file imports only torch and transformers.

Length limit. The model has 512 positions, and normalize_text inserts one <mask> after every token it flags as
non-standard before scoring, so a comment of n sub-word tokens can grow to n + 2 + n positions. Past 512 the GPU
fails with "index out of bounds" (it did, on a long comment). A comment longer than MAX_TOKENS is therefore
normalized in windows of at most MAX_TOKENS tokens, cut at word starts, and the pieces are joined; the training
models read at most 200 tokens anyway.

Run one shard per GPU:  python visolex_normalize.py --shard 0 --nshards 2 ... ; then merge with --merge.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_TOKENS = 250  # 2 * 250 + 2 = 502 <= 512 even if every token gets a <mask>


def comments(vg: Path, mix_dir: Path) -> list[tuple[str, str, str]]:
    """(corpus, id, text) for every comment, in a fixed order."""
    import pandas as pd
    rows = []
    for name in ("train", "val", "test"):
        df = pd.read_csv(vg / f"{name}.csv", dtype=str, keep_default_na=False)
        rows += [("vigoemotions", i, t) for i, t in zip(df.id, df.text)]
    mix = pd.read_csv(mix_dir / "vigomix.csv", dtype=str, keep_default_na=False)
    rows += [("vigomix", i, t) for i, t in zip(mix.id, mix.text)]
    keys = [(c, i) for c, i, _ in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("an id repeats within a corpus")
    return rows


def windows(tokens: list[str], limit: int = MAX_TOKENS) -> list[list[str]]:
    """Split sub-word tokens into runs of at most `limit`, cutting before a word-start token ("▁...") when one exists."""
    out, start = [], 0
    while start < len(tokens):
        end = min(start + limit, len(tokens))
        if end < len(tokens):
            cut = next((j for j in range(end, start, -1) if tokens[j].startswith("▁")), None)
            end = cut or end
        out.append(tokens[start:end])
        start = end
    return out


def normalize(model, tokenizer, text: str, device: str) -> str:
    if not text.strip():
        return text
    tokens = tokenizer.tokenize(text)
    if len(tokens) <= MAX_TOKENS:
        return model.normalize_text(tokenizer, text, device=device)[0]
    parts = [tokenizer.convert_tokens_to_string(w).strip() for w in windows(tokens)]
    return " ".join(model.normalize_text(tokenizer, p, device=device)[0] for p in parts if p)


def run(args) -> None:
    import torch
    from transformers import AutoModelForMaskedLM, AutoTokenizer
    spec = json.loads((HERE / "config.json").read_text(encoding="utf-8"))["visolex"]
    rows = comments(Path(args.vigoemotions), Path(args.vigomix))[args.shard::args.nshards]
    if args.smoke:
        rows = rows[:20]
    device = f"cuda:{args.shard % max(torch.cuda.device_count(), 1)}" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(spec["hf"], revision=spec["revision"])
    model = AutoModelForMaskedLM.from_pretrained(spec["hf"], revision=spec["revision"], trust_remote_code=True)
    model.to(device).eval()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0, changed = time.time(), 0
    with open(out / f"shard{args.shard}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["corpus", "id", "text"])
        for k, (corpus, cid, text) in enumerate(rows):
            norm = normalize(model, tokenizer, text, device)
            changed += norm != text
            w.writerow([corpus, cid, norm])
            if k % 500 == 0:
                print(f"[shard {args.shard}] {k}/{len(rows)} ({time.time() - t0:.0f}s)", flush=True)
    meta = {"shard": args.shard, "nshards": args.nshards, "rows": len(rows), "changed": changed,
            "checkpoint": spec, "hf_commit": getattr(model.config, "_commit_hash", None), "device": device,
            "seconds": round(time.time() - t0, 1), "smoke": args.smoke,
            "versions": {"torch": torch.__version__, "transformers": __import__("transformers").__version__}}
    (out / f"shard{args.shard}.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[shard {args.shard}] done: {len(rows)} comments, {changed} changed ({meta['seconds']:.0f}s)")


def merge(args) -> None:
    """Join the shards into visolex_texts.csv, sorted by corpus and id, and check every comment is there once."""
    out = Path(args.out)
    rows = []
    for p in sorted(out.glob("shard*.csv")):
        with open(p, encoding="utf-8", newline="") as f:
            rows += [tuple(r) for r in list(csv.reader(f))[1:]]
    expected = {(c, i) for c, i, _ in comments(Path(args.vigoemotions), Path(args.vigomix))}
    got = [(c, i) for c, i, _ in rows]
    if len(got) != len(set(got)) or set(got) != expected:
        raise ValueError(f"shards cover {len(set(got))} of {len(expected)} comments ({len(got)} rows)")
    rows.sort(key=lambda r: (r[0], r[1]))
    with open(out / "visolex_texts.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["corpus", "id", "text"])
        w.writerows(rows)
    print(f"[merge] wrote {out / 'visolex_texts.csv'}: {len(rows)} comments")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--vigoemotions", required=True)
    p.add_argument("--vigomix", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--nshards", type=int, default=1)
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--merge", action="store_true")
    args = p.parse_args()
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    merge(args) if args.merge else run(args)


if __name__ == "__main__":
    main()
