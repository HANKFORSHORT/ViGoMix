"""Step 4: validate manual votes, apply conservative PII policy, report metrics."""
from __future__ import annotations

import csv
import json
import random
import shlex
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

from .step1_prefilter import (load_text_cache, pii_types, prefilter_summary, read_csv,
                              word_count, write_csv)
from .step2_gold import cohen_kappa

VOTE_FIELDS = ["key", "code_mixed", "pii"]


def validate_votes(settings: dict, manifest: list[dict[str, str]], logger, write_issues: bool = True):
    """Return accepted votes, local validation issues, and missing keys by voter."""
    root = settings["paths"]["output"] / "4_votes"
    by_batch: dict[str, set[str]] = {}
    for row in manifest:
        by_batch.setdefault(row["batch"], set()).add(row["key"])
    expected = set(row["key"] for row in manifest)
    accepted: dict[str, dict[str, tuple[int, int]]] = {}
    issues: list[dict[str, str]] = []
    missing: dict[str, set[str]] = {}
    for voter in settings["voters"]:
        records: dict[str, list[tuple[int, int]]] = {}
        folder = root / voter
        for path in sorted(folder.glob("*.csv")):
            batch = path.stem
            if batch not in by_batch:
                issues.append({"voter": voter, "batch": batch, "key": "", "problem": "unknown_batch"})
                continue
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as stream:
                    reader = csv.DictReader(stream, strict=True)
                    if reader.fieldnames != VOTE_FIELDS:
                        issues.append({"voter": voter, "batch": batch, "key": "", "problem": "wrong_header"})
                        continue
                    rows = list(reader)
            except (UnicodeError, csv.Error, OSError):
                issues.append({"voter": voter, "batch": batch, "key": "", "problem": "parse_error"})
                continue
            for row in rows:
                key = row.get("key") or ""
                if key not in by_batch[batch]:
                    issues.append({"voter": voter, "batch": batch, "key": key, "problem": "unknown_key"})
                elif row.get("code_mixed") not in {"0", "1"} or row.get("pii") not in {"0", "1"} or None in row:
                    issues.append({"voter": voter, "batch": batch, "key": key, "problem": "invalid_value"})
                else:
                    records.setdefault(key, []).append((int(row["code_mixed"]), int(row["pii"])))
        accepted[voter] = {}
        for key, values in records.items():
            if len(set(values)) > 1:
                issues.append({"voter": voter, "batch": "multiple", "key": key, "problem": "conflicting_duplicate"})
            else:
                accepted[voter][key] = values[0]
                if len(values) > 1:
                    issues.append({"voter": voter, "batch": "multiple", "key": key, "problem": "identical_duplicate_kept"})
        missing[voter] = expected - set(accepted[voter])
        for key in sorted(missing[voter]):
            issues.append({"voter": voter, "batch": "", "key": key, "problem": "missing"})
    if write_issues:
        write_csv(root / "validation.csv", ["voter", "batch", "key", "problem"], issues)
        for issue in issues:
            if issue["problem"] != "missing":
                logger.warning("Vote issue %s/%s: %s key=%s", issue["voter"], issue["batch"], issue["problem"], issue["key"])
        for voter, keys in missing.items():
            if keys:
                command = shlex.join([sys.executable, "-m", "filter", "export", "--missing", voter])
                logger.warning("%s has %d missing keys. Run %s", voter, len(keys), command)
    return accepted, issues, missing


def majority(values: list[int]) -> int:
    return int(sum(values) > len(values) / 2)


def pii_decision(flags: list[int], rule: str) -> bool:
    return any(flags) if rule == "any" else sum(flags) > len(flags) / 2


def confusion(truth: list[int], predicted: list[int]) -> dict:
    if len(truth) != len(predicted):
        raise ValueError("Metric arrays have different lengths")
    tp = sum(t == 1 and p == 1 for t, p in zip(truth, predicted))
    fp = sum(t == 0 and p == 1 for t, p in zip(truth, predicted))
    fn = sum(t == 1 and p == 0 for t, p in zip(truth, predicted))
    tn = sum(t == 0 and p == 0 for t, p in zip(truth, predicted))
    n = len(truth)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"n": n, "TP": tp, "FP": fp, "FN": fn, "TN": tn, "Accuracy": round(100 * (tp + tn) / n, 2) if n else None, "Precision": round(100 * precision, 2), "Recall": round(100 * recall, 2), "F1": round(100 * f1, 2)}


def bootstrap_f1(truth: list[int], predicted: list[int], samples: int, seed: int) -> list[float] | None:
    if not truth:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(samples):
        indices = [rng.randrange(len(truth)) for _ in truth]
        values.append(confusion([truth[i] for i in indices], [predicted[i] for i in indices])["F1"])
    values.sort()
    return [values[int(.025 * (samples - 1))], values[int(.975 * (samples - 1))]]


def fleiss_kappa(votes: list[list[int]]) -> float | None:
    if not votes:
        return None
    raters = len(votes[0])
    if raters < 2 or any(len(row) != raters for row in votes):
        raise ValueError("Fleiss kappa requires a fixed number of raters")
    positive = sum(sum(row) for row in votes) / (len(votes) * raters)
    expected = positive**2 + (1 - positive)**2
    observed = sum((sum(row) * (sum(row) - 1) + (raters - sum(row)) * (raters - sum(row) - 1)) / (raters * (raters - 1)) for row in votes) / len(votes)
    return (observed - expected) / (1 - expected) if expected < 1 else None


def _gold_evaluation(settings: dict, prefilter: dict, accepted: dict, merged: dict, cache: dict) -> tuple[dict | None, list[dict]]:
    root = settings["paths"]["output"]
    gold_path = root / "2_gold" / "gold.csv"
    if not gold_path.exists():
        return None, []
    gold = {row["key"]: int(row["label"]) for row in read_csv(gold_path)}
    sample = {row["key"]: row for row in read_csv(root / "2_gold" / "sample.csv")}
    all_keys = sorted(key for key in gold if key in merged and merged[key]["fully_voted"])
    truth = [gold[key] for key in all_keys]
    approaches: dict[str, list[int]] = {"lingua pre-filter alone": [int(prefilter[key]["lingua_pass"]) for key in all_keys]}
    for voter in settings["voters"]:
        approaches[f"{voter} alone"] = [accepted[voter][key][0] for key in all_keys]
    approaches["Ensemble (majority)"] = [merged[key]["ensemble"] for key in all_keys]
    approaches["Full pipeline (lingua → ensemble)"] = [int(prefilter[key]["lingua_pass"]) * merged[key]["ensemble"] for key in all_keys]
    metrics = {}
    by_stratum = {"pass": {}, "reject": {}}
    for name, predictions in approaches.items():
        values = confusion(truth, predictions)
        values["F1_CI_95"] = bootstrap_f1(truth, predictions, settings["bootstrap_samples"], settings["bootstrap_seed"])
        metrics[name] = values
        for stratum in by_stratum:
            selected = [i for i, key in enumerate(all_keys) if sample[key]["stratum"] == stratum]
            by_stratum[stratum][name] = confusion([truth[i] for i in selected], [predictions[i] for i in selected])
    annotators_a = {row["key"]: int(row["label"]) for row in read_csv(root / "2_gold" / "annotator_A.csv")}
    annotators_b = {row["key"]: int(row["label"]) for row in read_csv(root / "2_gold" / "annotator_B.csv")}
    sample_keys = list(sample)
    agreement, kappa = cohen_kappa([annotators_a[key] for key in sample_keys], [annotators_b[key] for key in sample_keys])
    disagreement_count = sum(annotators_a[key] != annotators_b[key] for key in sample_keys)
    errors = []
    for key in all_keys:
        if merged[key]["ensemble"] != gold[key]:
            text = cache[prefilter[key]["id"]]
            errors.append({"key": key, "text": text, "gold": gold[key], "ensemble": merged[key]["ensemble"], "error": "FP" if merged[key]["ensemble"] else "FN", "no_diacritic": int(not any(ch in "ăâđêôơưĂÂĐÊÔƠƯ" or "\u0300" <= ch <= "\u036f" or "\u1ea0" <= ch <= "\u1ef9" for ch in text)), "proper_noun_note": "", "notes": ""})
    result = {"size": len(gold), "evaluated_n": len(all_keys), "sampled_pass": sum(row["stratum"] == "pass" for row in sample.values()), "sampled_reject": sum(row["stratum"] == "reject" for row in sample.values()), "configured_reject_ratio": settings["gold_reject_ratio"], "annotator_percent_agreement": round(100 * agreement, 2), "annotator_cohen_kappa": None if kappa is None else round(kappa, 4), "adjudicated": disagreement_count, "metrics_unweighted": metrics, "per_stratum_metrics_unweighted": by_stratum, "ensemble_errors": {"FP": sum(row["error"] == "FP" for row in errors), "FN": sum(row["error"] == "FN" for row in errors), "no_diacritic": sum(row["no_diacritic"] for row in errors)}}
    recheck_dir = root / "2_gold" / "recheck"
    if (recheck_dir / "sample.csv").exists():
        info = {"items": len(read_csv(recheck_dir / "sample.csv")), "status": "pending"}
        if (recheck_dir / "gold.csv").exists() and (root / "2_gold" / "gold_v1.csv").exists():
            v1 = {row["key"]: row["label"] for row in read_csv(root / "2_gold" / "gold_v1.csv")}
            new = {row["key"]: row["label"] for row in read_csv(recheck_dir / "gold.csv")}
            ra = {row["key"]: int(row["label"]) for row in read_csv(recheck_dir / "annotator_A.csv")}
            rb = {row["key"]: int(row["label"]) for row in read_csv(recheck_dir / "annotator_B.csv")}
            agreement_r, kappa_r = cohen_kappa([ra[k] for k in new], [rb[k] for k in new])
            info.update({"status": "done", "changed": sum(v1[k] != new[k] for k in new),
                         "to_0": sum(v1[k] == "1" and new[k] == "0" for k in new), "to_1": sum(v1[k] == "0" and new[k] == "1" for k in new),
                         "percent_agreement": round(100 * agreement_r, 2), "cohen_kappa": None if kappa_r is None else round(kappa_r, 4),
                         "adjudicated": sum(ra[k] != rb[k] for k in new)})
        result["recheck"] = info
    return result, errors


STAGE_NAMES = {
    "input_ids": "Input comment IDs", "after_unavailable": "Text available",
    "after_duplicate_text": "After duplicate-text removal", "after_has_link": "After link removal",
    "after_emoji_or_symbol_only": "After emoji/symbol-only removal", "after_too_short": "After ≤ min_words removal",
    "after_pii": "After regex PII removal", "after_lingua": "Passed lingua pre-filter",
    "sent_to_llms": "Sent to LLM voters (candidates + gold)", "fully_voted": "Fully voted by all voters",
    "ensemble_positive": "Ensemble code-mixed", "after_llm_pii": "After LLM PII rule",
    "final": "Final corpus IDs",
}


def _fmt(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value:,.{digits}f}" if isinstance(value, float) else f"{value:,}" if isinstance(value, int) else str(value)


def _table(header: list[str], rows: list[list]) -> list[str]:
    align = ["---"] + ["---:"] * (len(header) - 1)
    return ["| " + " | ".join(header) + " |", "| " + " | ".join(align) + " |"] + ["| " + " | ".join(_fmt(cell) if not isinstance(cell, str) else cell for cell in row) + " |" for row in rows]


def _metric(value: dict, name: str, defined: bool) -> str:
    return _fmt(value[name]) if defined and value.get(name) is not None else "—"


def _render_report(report: dict) -> str:
    funnel = report["funnel"]
    by_stage = {row["stage"]: row["n"] for row in funnel}
    gold = report.get("gold")
    behavior = report["voter_behavior"]
    voters = list(report.get("voter_models", {}) or behavior["positive_percent"])
    lines = ["# Filter report", "",
             "Aggregate numbers only: no comment text or IDs. Generated by `python -m filter votes`; do not edit by hand.", "",
             "## 1. Summary", ""]
    summary_rows = [["Input comment IDs", by_stage.get("input_ids")], ["Sent to LLM voters", by_stage.get("sent_to_llms")],
                    ["Final corpus IDs", by_stage.get("final")], ["Final as % of input", f"{funnel[-1]['percent_input']:.2f}%"]]
    test = report.get("test_gold")
    if test and test.get("status") == "done":
        full = test["metrics_weighted"]["Full pipeline (corpus membership)"]
        ci = full["ci_95"]
        summary_rows += [["**Test gold** corpus precision / recall (weighted)", f"{_fmt(full['precision'])} / {_fmt(full['recall'])}"],
                         ["**Test gold** F1 (95% CI)", _fmt(full["f1"]) + (f" ({ci['f1'][0]:.2f}–{ci['f1'][1]:.2f})" if ci.get("f1") else "")]]
    elif test:
        summary_rows.append(["Test gold", f"sampled ({sum(test['sampled'].values())} items), labels pending"])
    if gold is not None:
        full = gold["metrics_unweighted"].get("Full pipeline (lingua → ensemble)")
        if full:
            ci = full.get("F1_CI_95")
            summary_rows += [["Development gold precision / recall (optimistic)", f"{full['Precision']:.2f} / {full['Recall']:.2f}"],
                             ["Development gold F1 (95% CI, optimistic)", f"{full['F1']:.2f}" + (f" ({ci[0]:.2f}–{ci[1]:.2f})" if ci else "")]]
    summary_rows.append(["Fleiss' kappa across voters", _fmt(behavior["fleiss_kappa"], 4) if behavior["fleiss_kappa"] is not None else "—"])
    lines += _table(["Quantity", "Value"], summary_rows)

    lines += ["", "## 2. Funnel", ""]
    rows, previous = [], None
    for row in funnel:
        removed = "" if previous is None or row["n"] > previous else _fmt(previous - row["n"])
        rows.append([STAGE_NAMES.get(row["stage"], row["stage"]), row["n"], f"{row['percent_input']:.2f}", removed or "—"])
        previous = row["n"]
    lines += _table(["Stage", "n", "% of input", "Removed at this step"], rows)
    lines += ["", "`Sent to LLM voters` exceeds `Passed lingua pre-filter` because the lingua-rejected gold items are also voted on; they are used only for evaluation and never enter the corpus."]

    lines += ["", "## 3. Heuristic, language, and PII filtering", "", "### Stage-1 drops (first failing rule)", ""]
    lines += _table(["Rule", "Dropped"], [[name, n] for name, n in report["stage1_reasons"].items()])
    lines += ["", "### Lingua rejects", ""]
    lines += _table(["Reason", "Rejected"], [[name, n] for name, n in report["lingua_reasons"].items()])
    lines += ["", "### Regex PII", ""]
    detected, dropped = report["regex_pii_types_detected"], report["regex_pii_dropped_by_type"]
    lines += _table(["Type", "Dropped by the PII rule", "All detections"], [[t, dropped.get(t, 0), detected.get(t, 0)] for t in sorted(set(detected) | set(dropped))])
    llm = report["llm_pii"]
    lines += ["", f"### LLM PII (rule: `{report['pii_vote_rule']}`)", ""]
    lines += _table(["Quantity", "n"], [["Voted items dropped", llm["dropped"]], ["…of which ensemble code-mixed lingua candidates", llm["positive_lingua_candidate_drops"]],
                                        ["Flagged by 1 voter", llm["flagged_by_1"]], ["Flagged by 2 voters", llm["flagged_by_2"]], ["Flagged by 3 voters", llm["flagged_by_3"]]]
                    + [[f"Flags from {voter}", llm["by_voter"].get(voter, 0)] for voter in voters])
    wc = report["word_count"]
    lines += ["", "### Word counts of available text", ""]
    lines += _table(["n", "min", "Q1", "median", "Q3", "max", "% ≤ 5", "% ≤ 10", "% ≤ 15"],
                    [[wc.get("n"), wc.get("min"), wc.get("q1"), wc.get("median"), wc.get("q3"), wc.get("max"), wc.get("percent_le_5"), wc.get("percent_le_10"), wc.get("percent_le_15")]])

    adjustments = report.get("post_vote_adjustments") or {}
    lines += ["", "## 4. Post-vote label adjustments", ""]
    if adjustments:
        lines += ["Rule-based overrides applied to the stored voter answers after voting, without new LLM runs. Sections 5–7 use the adjusted labels.", ""]
        rows = []
        for name, info in adjustments.items():
            rows.append([f"`{name}`", info["items"], info["labels_changed"], info["to_0"], info["to_1"], info["gold_items"]]
                        + [info["by_voter"].get(voter, 0) for voter in voters])
        lines += _table(["Adjustment log", "Items with a changed label", "Labels changed", "1 → 0", "0 → 1", "Gold items affected"] + voters, rows)
        if any(info["gold_items"] for info in adjustments.values()):
            lines += ["", "**Caution:** at least one adjustment changed gold items, and its rule was derived from the gold labels. The gold metrics below are therefore optimistic; confirm them on a fresh gold sample."]
    else:
        lines += ["None."]

    lines += ["", "## 5. Development gold set", "", "This set was sampled before voting and used to fix the guideline and the lexical policy, so its metrics are optimistic. Use section 6 for the pipeline's accuracy.", ""]
    if gold is None:
        lines += ["No gold.csv yet; accuracy metrics are pending."]
    else:
        recheck = gold.get("recheck")
        if recheck and recheck["status"] == "done":
            lines += [f"**Labels: v2.** {recheck['items']} items containing a listed borrowing or `AI` were re-labelled blind under the frozen guideline ({recheck['percent_agreement']:.2f}% agreement, Cohen's kappa {recheck['cohen_kappa']}, {recheck['adjudicated']} adjudicated); {recheck['changed']} labels changed from v1 ({recheck['to_0']} to 0, {recheck['to_1']} to 1). v1 labels are kept in `2_gold/gold_v1.csv`. The kappa below is from the original v1 annotation.", ""]
        elif recheck:
            lines += [f"**Labels: v1.** Re-check of {recheck['items']} items under the frozen guideline is pending (`filter recheckagree`).", ""]
        lines += [f"Gold size {gold['size']}; {gold['evaluated_n']} items have answers from all voters. Stratified sample: {gold['sampled_pass']} lingua-pass and {gold['sampled_reject']} lingua-reject (configured reject ratio {gold['configured_reject_ratio']:.2f}). Two annotators: {gold['annotator_percent_agreement']:.2f}% agreement, Cohen's kappa {gold['annotator_cohen_kappa']}; {gold['adjudicated']} disagreements adjudicated.",
                  "", "Positive class: code-mixed. The main table is unweighted over the stratified sample. The full-pipeline row predicts 0 for every lingua-rejected item. F1 confidence intervals are bootstrap 95% intervals.", ""]
        rows = []
        for name, value in gold["metrics_unweighted"].items():
            ci = value["F1_CI_95"]
            rows.append([name, value["n"], _fmt(value["Accuracy"]), _fmt(value["Precision"]), _fmt(value["Recall"]),
                         f"{value['F1']:.2f} ({ci[0]:.2f}–{ci[1]:.2f})" if ci else _fmt(value["F1"]), value["TP"], value["FP"], value["FN"], value["TN"]])
        lines += _table(["Approach", "n", "Accuracy", "Precision", "Recall", "F1 (95% CI)", "TP", "FP", "FN", "TN"], rows)
        for stratum, approaches in gold["per_stratum_metrics_unweighted"].items():
            lines += ["", f"### {stratum.capitalize()} stratum", ""]
            rows = []
            for name, value in approaches.items():
                has_pos = value["TP"] + value["FN"] > 0
                has_pred = value["TP"] + value["FP"] > 0
                rows.append([name, value["n"], _fmt(value["Accuracy"]), _metric(value, "Precision", has_pred), _metric(value, "Recall", has_pos),
                             _metric(value, "F1", has_pos or has_pred), value["TP"], value["FP"], value["FN"], value["TN"]])
            lines += _table(["Approach", "n", "Accuracy", "Precision", "Recall", "F1", "TP", "FP", "FN", "TN"], rows)
        lines += ["", "— = undefined (no gold positives or no positive predictions in the stratum)."]
        errors = gold.get("ensemble_errors", {})
        lines += ["", f"Ensemble errors on gold: {errors.get('FP', 0)} false positives, {errors.get('FN', 0)} false negatives ({errors.get('no_diacritic', 0)} of the errors are in text without diacritics). Local details: `data/filtered_data/2_gold/errors.csv`."]

    lines += ["", "## 6. Held-out test gold set", ""]
    if not test:
        lines += ["Not sampled yet: run `python -m filter testgold`."]
    elif test["status"] == "pending":
        lines += [f"Sampled, labels pending (run `testagree` after both annotators finish). Sampled / population per stratum: "
                  + "; ".join(f"{name} {test['sampled'][name]:,} / {test['population'].get(name, 0):,}" for name in test["sampled"]) + "."]
    else:
        lines += [f"{test['size']:,} comments never seen during development, stratified by pipeline outcome. Two annotators: {test['annotator_percent_agreement']:.2f}% agreement, Cohen's kappa {test['annotator_cohen_kappa']}; {test['adjudicated']} disagreements adjudicated.",
                  "", "Precision, recall, and F1 are weighted by inverse sampling probability, so they estimate the whole PII-safe population, not the sample. Intervals come from a stratified bootstrap. Model rows cover the voted population only (lingua rejects have no votes).", ""]
        lines += _table(["Stratum", "Population", "Sampled", "Gold positives", "% positive"],
                        [[name, info["population"], info["sampled"], info["positives"], _fmt(100 * info["positives"] / info["sampled"]) if info["sampled"] else "—"]
                         for name, info in test["per_stratum"].items()])
        lines += [""]
        rows = []
        for name, value in test["metrics_weighted"].items():
            ci = value["ci_95"]
            cell = lambda key: _fmt(value[key]) + (f" ({ci[key][0]:.2f}–{ci[key][1]:.2f})" if ci.get(key) else "")
            rows.append([name, value["population"], cell("precision"), cell("recall"), cell("f1")])
        lines += _table(["Approach", "Weighted population", "Precision (95% CI)", "Recall (95% CI)", "F1 (95% CI)"], rows)

    lines += ["", "## 7. Voter behaviour", ""]
    models = report.get("voter_models", {})
    lines += _table(["Voter", "Model", "% labelled code-mixed", "PII flags"],
                    [[f"`{voter}`", models.get(voter, voter), _fmt(behavior["positive_percent"].get(voter)), llm["by_voter"].get(voter, 0)] for voter in voters])
    lines += [""]
    lines += _table(["Pair", "n", "% agreement", "Cohen's kappa"],
                    [[next((f"`{a}` vs `{b}`" for a, b in combinations(voters, 2) if f"{a}_{b}" == pair), pair), value["n"], _fmt(value["percent_agreement"]), _fmt(value["cohen_kappa"], 4) if value["cohen_kappa"] is not None else "—"]
                     for pair, value in behavior["pairwise"].items()])
    lines += ["", f"Fleiss' kappa: {_fmt(behavior['fleiss_kappa'], 4) if behavior['fleiss_kappa'] is not None else '—'}. Unanimous: {behavior['unanimous']:,}; split (2–1): {behavior['split']:,}; partial agreement: {behavior['partial_agree']:,}; unresolved: {behavior['unresolved']:,}.", ""]
    return "\n".join(lines)


def _adjustment_summary(vote_dir: Path, gold_keys: set[str]) -> dict:
    """Aggregate counts from post-vote override logs (no text, no IDs)."""
    result = {}
    for path in sorted(vote_dir.glob("*_adjustments.csv")):
        rows = read_csv(path)
        keys = {row["key"] for row in rows if row["old_code_mixed"] != row["new_code_mixed"]}
        result[path.name] = {
            "items": len(keys),
            "labels_changed": sum(row["old_code_mixed"] != row["new_code_mixed"] for row in rows),
            "to_0": sum(row["old_code_mixed"] == "1" and row["new_code_mixed"] == "0" for row in rows),
            "to_1": sum(row["old_code_mixed"] == "0" and row["new_code_mixed"] == "1" for row in rows),
            "gold_items": len(keys & gold_keys),
            "by_voter": dict(Counter(row["voter"] for row in rows if row["old_code_mixed"] != row["new_code_mixed"])),
        }
    return result


def votes(settings: dict, logger, allow_partial: bool = False) -> dict:
    root = settings["paths"]["output"]
    manifest = read_csv(root / "3_batches" / "manifest.csv")
    if not manifest:
        raise ValueError("No exported batch manifest found")
    prefilter_rows = read_csv(root / "1_prefilter" / "prefilter.csv")
    prefilter = {row["key"]: row for row in prefilter_rows}
    cache = load_text_cache(settings["paths"]["read_cache"])
    accepted, issues, missing = validate_votes(settings, manifest, logger)
    voter_names = settings["voters"]
    keys = list(dict.fromkeys(row["key"] for row in manifest))
    if any(key not in prefilter for key in keys):
        raise ValueError("Manifest contains an unknown prefilter key")
    merged = {}
    merged_rows = []
    pii_rows = []
    final_rows = []
    full_keys = []
    partial_count = 0
    pii_flag_distribution = Counter()
    pii_by_voter = Counter()
    for key in keys:
        row = prefilter[key]
        votes_for_key = {voter: accepted[voter][key] for voter in voter_names if key in accepted[voter]}
        fully_voted = len(votes_for_key) == len(voter_names)
        partial = allow_partial and len(voter_names) == 3 and len(votes_for_key) == 2 and len(set(votes_for_key.values())) == 1
        valid = fully_voted or partial
        codes = [value[0] for value in votes_for_key.values()]
        flags = [value[1] for value in votes_for_key.values()]
        result = majority(codes) if valid else None
        agreement = ("unanimous" if len(set(codes)) == 1 else "split") if fully_voted else ("partial_agree" if partial else "unresolved")
        pii_any = int(any(flags))
        drop_pii = pii_decision(flags, settings["pii_vote_rule"]) if valid else False
        if fully_voted:
            full_keys.append(key)
            pii_flag_distribution[sum(flags)] += 1
            for voter, value in votes_for_key.items():
                if value[1]:
                    pii_by_voter[voter] += 1
        if partial:
            partial_count += 1
        if valid and drop_pii:
            pii_rows.append({"key": key, "flagging_voters": ";".join(v for v in voter_names if v in votes_for_key and votes_for_key[v][1])})
        text = cache.get(row["id"], "")
        final_eligible = valid and row["lingua_pass"] == "1" and result == 1 and not drop_pii and bool(text) and not pii_types(text, settings)
        if final_eligible:
            final_rows.append({"id": row["id"], "text": text})
        entry = {"key": key, "id": row["id"]}
        for voter in voter_names:
            value = votes_for_key.get(voter)
            entry[f"{voter}_code_mixed"] = "" if value is None else value[0]
            entry[f"{voter}_pii"] = "" if value is None else value[1]
        entry.update({"ensemble": "" if result is None else result, "agreement": agreement, "pii_any": pii_any, "pii_decision": int(drop_pii) if valid else ""})
        merged_rows.append(entry)
        merged[key] = {"ensemble": result, "agreement": agreement, "fully_voted": fully_voted, "pii_decision": drop_pii}
    vote_dir = root / "4_votes"
    fields = ["key", "id"] + [field for voter in voter_names for field in (f"{voter}_code_mixed", f"{voter}_pii")] + ["ensemble", "agreement", "pii_any", "pii_decision"]
    write_csv(vote_dir / "votes_merged.csv", fields, merged_rows)
    write_csv(vote_dir / "pii_dropped.csv", ["key", "flagging_voters"], pii_rows)
    write_csv(root / "id" / f"{settings['run_name']}.csv", ["id"], final_rows)
    write_csv(root / "id_readed" / f"{settings['run_name']}.csv", ["id", "text"], final_rows)
    summary = prefilter_summary(prefilter_rows, [word_count(cache[row["id"]]) for row in prefilter_rows if cache.get(row["id"])])
    n_input = len(prefilter_rows)
    def add(stage: str, count: int):
        summary["funnel"].append({"stage": stage, "n": count, "percent_input": round(100 * count / n_input, 2) if n_input else 0.0})
    add("sent_to_llms", len(keys))
    add("fully_voted", len(full_keys))
    add("ensemble_positive", sum(merged[key]["ensemble"] == 1 for key in keys if merged[key]["ensemble"] is not None))
    add("after_llm_pii", sum(merged[key]["ensemble"] == 1 and not merged[key]["pii_decision"] for key in keys if merged[key]["ensemble"] is not None))
    add("final", len(final_rows))
    positive_percent = {voter: round(100 * sum(value[0] for value in accepted[voter].values()) / len(accepted[voter]), 2) if accepted[voter] else None for voter in voter_names}
    pairwise = {}
    for a, b in combinations(voter_names, 2):
        common = sorted(set(accepted[a]) & set(accepted[b]))
        agreement, kappa = cohen_kappa([accepted[a][key][0] for key in common], [accepted[b][key][0] for key in common]) if common else (None, None)
        pairwise[f"{a}_{b}"] = {"n": len(common), "percent_agreement": None if agreement is None else round(100 * agreement, 2), "cohen_kappa": None if kappa is None else round(kappa, 4)}
    fleiss = fleiss_kappa([[accepted[voter][key][0] for voter in voter_names] for key in full_keys])
    summary["voter_models"] = {voter: settings.get("voter_models", {}).get(voter, voter) for voter in voter_names}
    summary["voter_behavior"] = {"positive_percent": positive_percent, "pairwise": pairwise, "fleiss_kappa": None if fleiss is None else round(fleiss, 4), "unanimous": sum(merged[key]["agreement"] == "unanimous" for key in full_keys), "split": sum(merged[key]["agreement"] == "split" for key in full_keys), "partial_agree": partial_count, "unresolved": sum(merged[key]["ensemble"] is None for key in keys)}
    summary["pii_vote_rule"] = settings["pii_vote_rule"]
    summary["llm_pii"] = {"dropped": len(pii_rows), "positive_lingua_candidate_drops": sum(merged[key]["ensemble"] == 1 and merged[key]["pii_decision"] and prefilter[key]["lingua_pass"] == "1" for key in keys), "by_voter": dict(pii_by_voter), "flagged_by_1": pii_flag_distribution[1], "flagged_by_2": pii_flag_distribution[2], "flagged_by_3": pii_flag_distribution[3]}
    summary["vote_validation"] = {"issues": dict(Counter(issue["problem"] for issue in issues)), "missing_by_voter": {voter: len(keys_missing) for voter, keys_missing in missing.items()}}
    gold, errors = _gold_evaluation(settings, prefilter, accepted, merged, cache)
    summary["gold"] = gold
    gold_path = root / "2_gold" / "gold.csv"
    from .test_gold import evaluate_test_gold
    summary["test_gold"] = evaluate_test_gold(settings, accepted)
    summary["post_vote_adjustments"] = _adjustment_summary(vote_dir, {row["key"] for row in read_csv(gold_path)} if gold_path.exists() else set())
    if gold is not None:
        write_csv(root / "2_gold" / "errors.csv", ["key", "text", "gold", "ensemble", "error", "no_diacritic", "proper_noun_note", "notes"], errors)
    report_dir = settings["paths"]["report"]
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (report_dir / "report.md").write_text(_render_report(summary), encoding="utf-8")
    logger.info("Votes: %d sent, %d fully voted, %d unresolved, %d LLM PII dropped, %d final IDs", len(keys), len(full_keys), summary["voter_behavior"]["unresolved"], len(pii_rows), len(final_rows))
    return summary
