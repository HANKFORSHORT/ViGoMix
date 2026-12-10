"""Step 2: stratified YouTube gold sample and two-annotator adjudication."""
from __future__ import annotations

import random
from pathlib import Path

from .step1_prefilter import load_text_cache, read_csv, write_csv


def cohen_kappa(a: list[int], b: list[int]) -> tuple[float, float | None]:
    if len(a) != len(b) or not a:
        raise ValueError("Kappa requires equally sized nonempty label lists")
    agreement = sum(x == y for x, y in zip(a, b)) / len(a)
    pa = sum(x == 1 for x in a) / len(a)
    pb = sum(x == 1 for x in b) / len(b)
    expected = pa * pb + (1 - pa) * (1 - pb)
    kappa = (agreement - expected) / (1 - expected) if expected < 1 else None
    return agreement, kappa


def make_gold_sample(settings: dict, logger) -> None:
    output = settings["paths"]["output"]
    folder = output / "2_gold"
    if any((folder / name).exists() for name in ("annotator_A.csv", "annotator_B.csv", "sample.csv")):
        raise ValueError("Gold annotation files already exist; refusing to overwrite human work")
    rows = read_csv(output / "1_prefilter" / "prefilter.csv")
    cache = load_text_cache(settings["paths"]["read_cache"])
    groups = {"pass": [], "reject": []}
    for row in rows:
        if not row["stage1_reason"]:
            groups["pass" if row["lingua_pass"] == "1" else "reject"].append(row)
    total_available = sum(map(len, groups.values()))
    if not total_available:
        raise ValueError("No stage-1-passing comments available for gold sampling")
    target = min(settings["gold_size"], total_available)
    wanted_reject = round(target * settings["gold_reject_ratio"])
    n_reject = min(wanted_reject, len(groups["reject"]))
    n_pass = min(target - n_reject, len(groups["pass"]))
    shortage = target - n_reject - n_pass
    if shortage:
        extra_reject = min(shortage, len(groups["reject"]) - n_reject)
        n_reject += extra_reject
        n_pass += min(shortage - extra_reject, len(groups["pass"]) - n_pass)
    rng = random.Random(settings["seed"])
    selected = []
    for name, n in (("pass", n_pass), ("reject", n_reject)):
        for row in rng.sample(groups[name], n):
            selected.append({"key": row["key"], "stratum": name, "weight": round(len(groups[name]) / n, 8) if n else 0, "text": cache[row["id"]]})
    rng.shuffle(selected)
    annotations = [{"key": row["key"], "text": row["text"], "label": ""} for row in selected]
    write_csv(folder / "annotator_A.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "annotator_B.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "sample.csv", ["key", "stratum", "weight"], selected)
    logger.info("Gold sample: %d items (%d lingua pass, %d lingua reject)", len(selected), n_pass, n_reject)


def _read_labels(path: Path, expected_keys: set[str]) -> dict[str, int]:
    rows = read_csv(path)
    if set(row["key"] for row in rows) != expected_keys or len(rows) != len(expected_keys):
        raise ValueError(f"{path.name} keys do not match the gold sample")
    if any(row.get("label") not in {"0", "1"} for row in rows):
        raise ValueError(f"Fill every label in {path.name} with 0 or 1")
    return {row["key"]: int(row["label"]) for row in rows}


def agree(settings: dict, logger, folder_name: str = "2_gold") -> dict:
    folder = settings["paths"]["output"] / folder_name
    sample = read_csv(folder / "sample.csv")
    keys = [row["key"] for row in sample]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate gold keys")
    labels_a = _read_labels(folder / "annotator_A.csv", set(keys))
    labels_b = _read_labels(folder / "annotator_B.csv", set(keys))
    agreement, kappa = cohen_kappa([labels_a[key] for key in keys], [labels_b[key] for key in keys])
    old = {}
    disagreements_path = folder / "disagreements.csv"
    if disagreements_path.exists():
        old = {row["key"]: row.get("final_label", "") for row in read_csv(disagreements_path)}
    cache = load_text_cache(settings["paths"]["read_cache"])
    prefilter = {row["key"]: row["id"] for row in read_csv(settings["paths"]["output"] / "1_prefilter" / "prefilter.csv")}
    disagreements = [{"key": key, "text": cache[prefilter[key]], "label_A": labels_a[key], "label_B": labels_b[key], "final_label": old.get(key, "")} for key in keys if labels_a[key] != labels_b[key]]
    write_csv(disagreements_path, ["key", "text", "label_A", "label_B", "final_label"], disagreements)
    pending = [row for row in disagreements if row["final_label"] not in {"0", "1"}]
    if not pending:
        final = [{"key": key, "label": old[key] if labels_a[key] != labels_b[key] else str(labels_a[key])} for key in keys]
        write_csv(folder / "gold.csv", ["key", "label"], final)
        if folder_name == "2_gold" and (folder / "recheck" / "gold.csv").exists():
            write_csv(folder / "gold_v1.csv", ["key", "label"], final)
            merge_recheck(settings, logger)
    elif (folder / "gold.csv").exists():
        raise ValueError("Gold labels are stale while disagreements remain unadjudicated")
    logger.info("Annotator agreement: %.2f%%, kappa=%s, disagreements=%d, pending=%d", 100 * agreement, "undefined" if kappa is None else f"{kappa:.4f}", len(disagreements), len(pending))
    return {"n": len(keys), "percent_agreement": round(100 * agreement, 2), "cohen_kappa": None if kappa is None else round(kappa, 4), "disagreements": len(disagreements), "adjudicated": len(disagreements) - len(pending), "pending": len(pending)}


def _recheck_keys(settings: dict, keys: list[str], texts: dict[str, str]) -> list[str]:
    """Development gold keys whose text the frozen lexical policy can affect."""
    from .lexical_policy import AI_RE, build_vocabulary, english_evidence
    policy = settings["lexical_policy"]
    borrowings = {word.lower() for word in policy["borrowings"]}
    vocabulary = build_vocabulary(texts.values())
    return [key for key in keys
            if english_evidence(texts[key], policy, vocabulary) & borrowings or AI_RE.search(texts[key])]


def make_recheck(settings: dict, logger) -> int:
    """Export development gold items touched by the frozen guideline for blind re-labelling.

    Items are selected by rule (listed borrowing or AI in the text), never by model
    errors, so the re-check cannot favour the voters. Old labels are not shown.
    """
    output = settings["paths"]["output"]
    folder = output / "2_gold" / "recheck"
    if any((folder / name).exists() for name in ("annotator_A.csv", "annotator_B.csv", "sample.csv")):
        raise ValueError("Re-check files already exist; refusing to overwrite human work")
    gold = read_csv(output / "2_gold" / "gold.csv")
    prefilter = {row["key"]: row["id"] for row in read_csv(output / "1_prefilter" / "prefilter.csv")}
    cache = load_text_cache(settings["paths"]["read_cache"])
    texts = {row["key"]: cache[prefilter[row["key"]]] for row in gold}
    keys = _recheck_keys(settings, [row["key"] for row in gold], texts)
    random.Random(settings["seed"] + 1).shuffle(keys)
    annotations = [{"key": key, "text": texts[key], "label": ""} for key in keys]
    write_csv(folder / "annotator_A.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "annotator_B.csv", ["key", "text", "label"], annotations)
    write_csv(folder / "sample.csv", ["key"], [{"key": key} for key in keys])
    logger.info("Development gold re-check: %d items exported", len(keys))
    return len(keys)


def merge_recheck(settings: dict, logger) -> dict | None:
    """Write 2_gold/gold.csv = gold_v1.csv with adjudicated re-check labels applied."""
    folder = settings["paths"]["output"] / "2_gold"
    recheck = folder / "recheck" / "gold.csv"
    if not recheck.exists():
        return None
    v1_path = folder / "gold_v1.csv"
    if not v1_path.exists():
        write_csv(v1_path, ["key", "label"], read_csv(folder / "gold.csv"))
    v1 = read_csv(v1_path)
    new = {row["key"]: row["label"] for row in read_csv(recheck)}
    if not set(new) <= {row["key"] for row in v1}:
        raise ValueError("Re-check keys are not in the development gold set")
    merged = [{"key": row["key"], "label": new.get(row["key"], row["label"])} for row in v1]
    write_csv(folder / "gold.csv", ["key", "label"], merged)
    changed = sum(row["label"] != new[row["key"]] for row in v1 if row["key"] in new)
    logger.info("Development gold v2: %d re-checked, %d labels changed from v1", len(new), changed)
    return {"rechecked": len(new), "changed": changed}


def recheck_agree(settings: dict, logger) -> dict:
    result = agree(settings, logger, "2_gold/recheck")
    result["merge"] = merge_recheck(settings, logger)
    return result
