"""Held-out test gold set, sampled by pipeline outcome after voting.

The development gold set (``2_gold/``) shaped the guideline and the lexical
policy, so its metrics are optimistic. This module samples a fresh set of
comments that were never in the development sample, stratified by what the
pipeline decided:

* ``final``: in the final corpus (estimates corpus precision);
* ``vote_negative``: passed lingua, ensemble 0, not PII-dropped (missed positives);
* ``lingua_reject``: passed stage 1, rejected by lingua (positives lingua lost).

Comments dropped for PII (regex or LLM) are outside the evaluation population:
they never enter the corpus whatever their label, and annotators should not see
them. Each sampled item carries an inverse-probability weight, so the report can
estimate precision and recall over the whole PII-safe population.
"""
from __future__ import annotations

import random

from .step1_prefilter import load_text_cache, read_csv, write_csv
from .step2_gold import cohen_kappa

STRATA = ("final", "vote_negative", "lingua_reject")
SAMPLE_FIELDS = ["key", "stratum", "population", "sampled", "weight"]


def _populations(settings: dict) -> tuple[dict[str, list[dict]], dict]:
    root = settings["paths"]["output"]
    prefilter = read_csv(root / "1_prefilter" / "prefilter.csv")
    dev_keys = {row["key"] for row in read_csv(root / "2_gold" / "sample.csv")} \
        if (root / "2_gold" / "sample.csv").exists() else set()
    merged_path = root / "4_votes" / "votes_merged.csv"
    if not merged_path.exists():
        raise ValueError("Run `filter votes` before sampling the test gold set")
    merged = {row["key"]: row for row in read_csv(merged_path)}
    final_ids = {row["id"] for row in read_csv(root / "id" / f"{settings['run_name']}.csv")}
    groups: dict[str, list[dict]] = {name: [] for name in STRATA}
    for row in prefilter:
        if row["stage1_reason"] or row["key"] in dev_keys:
            continue
        if row["lingua_pass"] == "0":
            groups["lingua_reject"].append(row)
        elif row["id"] in final_ids:
            groups["final"].append(row)
        else:
            vote = merged.get(row["key"])
            if vote and vote["ensemble"] == "0" and vote["pii_decision"] == "0":
                groups["vote_negative"].append(row)
    return groups, merged


def make_test_sample(settings: dict, logger) -> dict:
    options = settings["test_gold"]
    folder = settings["paths"]["output"] / options["folder"]
    if any((folder / name).exists() for name in ("annotator_A.csv", "annotator_B.csv", "sample.csv")):
        raise ValueError("Test gold files already exist; refusing to overwrite human work")
    groups, _ = _populations(settings)
    cache = load_text_cache(settings["paths"]["read_cache"])
    rng = random.Random(options["seed"])
    selected = []
    for name in STRATA:
        population = len(groups[name])
        n = min(options["sizes"][name], population)
        if not n:
            logger.warning("Test gold: stratum %s is empty", name)
            continue
        for row in rng.sample(groups[name], n):
            selected.append({"key": row["key"], "stratum": name, "population": population, "sampled": n,
                             "weight": round(population / n, 8), "text": cache[row["id"]]})
    rng.shuffle(selected)  # annotators cannot infer the stratum from the order
    annotations = [{"key": row["key"], "text": row["text"], "label": ""} for row in selected]
    write_csv(folder / "annotator_A.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "annotator_B.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "sample.csv", SAMPLE_FIELDS, selected)
    counts = {name: sum(row["stratum"] == name for row in selected) for name in STRATA}
    logger.info("Test gold sample: %d items %s from populations %s", len(selected), counts,
                {name: len(rows) for name, rows in groups.items()})
    return counts


def _weighted(rows: list[dict], predict) -> dict:
    """Weighted confusion over sampled rows; predict(row) returns 0/1 or None (skip)."""
    tp = fp = fn = tn = 0.0
    for row in rows:
        prediction = predict(row)
        if prediction is None:
            continue
        weight, truth = row["weight"], row["label"]
        if prediction and truth:
            tp += weight
        elif prediction:
            fp += weight
        elif truth:
            fn += weight
        else:
            tn += weight
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else (0.0 if precision is not None and recall is not None else None)
    return {"precision": precision, "recall": recall, "f1": f1, "population": tp + fp + fn + tn}


def _bootstrap(rows: list[dict], predict, samples: int, seed: int) -> dict:
    """Stratified bootstrap 95% intervals for weighted precision, recall, and F1."""
    rng = random.Random(seed)
    by_stratum: dict[str, list[dict]] = {}
    for row in rows:
        by_stratum.setdefault(row["stratum"], []).append(row)
    draws = {"precision": [], "recall": [], "f1": []}
    for _ in range(samples):
        resampled = [rng.choice(group) for group in by_stratum.values() for _ in group]
        values = _weighted(resampled, predict)
        for name in draws:
            if values[name] is not None:
                draws[name].append(values[name])
    intervals = {}
    for name, values in draws.items():
        values.sort()
        intervals[name] = [round(100 * values[int(0.025 * (len(values) - 1))], 2), round(100 * values[int(0.975 * (len(values) - 1))], 2)] if values else None
    return intervals


def evaluate_test_gold(settings: dict, accepted: dict) -> dict | None:
    """Return aggregate test-set metrics, or a pending notice, or None if no sample exists."""
    options = settings.get("test_gold")
    if not options:
        return None
    folder = settings["paths"]["output"] / options["folder"]
    if not (folder / "sample.csv").exists():
        return None
    sample = read_csv(folder / "sample.csv")
    counts = {name: sum(row["stratum"] == name for row in sample) for name in STRATA}
    populations = {row["stratum"]: int(row["population"]) for row in sample}
    if not (folder / "gold.csv").exists():
        return {"status": "pending", "sampled": counts, "population": populations}
    labels = {row["key"]: int(row["label"]) for row in read_csv(folder / "gold.csv")}
    rows = [{"key": row["key"], "stratum": row["stratum"], "weight": float(row["weight"]), "label": labels[row["key"]]} for row in sample]
    a = {row["key"]: int(row["label"]) for row in read_csv(folder / "annotator_A.csv")}
    b = {row["key"]: int(row["label"]) for row in read_csv(folder / "annotator_B.csv")}
    keys = [row["key"] for row in sample]
    agreement, kappa = cohen_kappa([a[key] for key in keys], [b[key] for key in keys])

    def voter_predict(voter):
        return lambda row: accepted[voter][row["key"]][0] if row["key"] in accepted[voter] else None

    approaches = {"Full pipeline (corpus membership)": lambda row: int(row["stratum"] == "final")}
    voted = [row for row in rows if row["stratum"] != "lingua_reject"]
    for voter in settings["voters"]:
        approaches[f"{voter} alone (voted population)"] = voter_predict(voter)
    approaches["Ensemble (voted population)"] = lambda row: int(row["stratum"] == "final")
    metrics = {}
    for index, (name, predict) in enumerate(approaches.items()):
        subset = rows if name.startswith("Full pipeline") else voted
        values = _weighted(subset, predict)
        intervals = _bootstrap(subset, predict, settings["bootstrap_samples"], settings["bootstrap_seed"] + index)
        metrics[name] = {key: None if values[key] is None else round(100 * values[key], 2) for key in ("precision", "recall", "f1")}
        metrics[name]["ci_95"] = intervals
        metrics[name]["population"] = round(values["population"])
    per_stratum = {name: {"sampled": counts[name], "population": populations.get(name, 0),
                          "positives": sum(row["label"] for row in rows if row["stratum"] == name)} for name in STRATA}
    return {"status": "done", "size": len(rows), "per_stratum": per_stratum,
            "annotator_percent_agreement": round(100 * agreement, 2),
            "annotator_cohen_kappa": None if kappa is None else round(kappa, 4),
            "adjudicated": sum(a[key] != b[key] for key in keys), "metrics_weighted": metrics}
