"""Step 1: read IDs, reuse scraper rehydration, drop unsafe text, apply lenient lingua."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import statistics
from collections import Counter
from functools import lru_cache
from pathlib import Path

from lingua import Language, LanguageDetectorBuilder

from scraper.common import load_config
from scraper.read import _fetch_texts, _load_key, requests

WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)
TOKEN_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
VI_DIACRITIC_RE = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯ\u00c0-\u00c3\u00c8-\u00ca\u00cc-\u00cd\u00d2-\u00d5\u00d9-\u00da\u00dd\u00e0-\u00e3\u00e8-\u00ea\u00ec-\u00ed\u00f2-\u00f5\u00f9-\u00fa\u00fd\u1ea0-\u1ef9]")
LINK_RE = re.compile(r"(?:https?://|www\.)\S+|(?<![\w@.])(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?::\d+)?(?:/\S*)?", re.I)
EMAIL_RE = re.compile(r"(?<!\w)[\w.+-]+\s*(?:@|\(at\)|\[at\])\s*[\w-]+(?:\s*(?:\.|\(dot\)|\[dot\])\s*[\w-]+)+", re.I)
NUMBER_RE = re.compile(r"(?<!\w)\+?\d(?:[\s.\-]?\d){8,}(?!\w)")
HANDLE_RE = re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{2,}")
SOCIAL_RE = re.compile(r"(?<!\w)(?:fb|facebook|instagram|tiktok)\.com/\S+|\big\s*:\s*[A-Za-z0-9_.]+|\btiktok\s+@[A-Za-z0-9_.]+", re.I)
CURRENCY_AFTER_RE = re.compile(r"^\s*(?:đ|đồng|vnd|usd|k|triệu|tỷ|lượt|views?|người)\b", re.I)
CURRENCY_BEFORE_RE = re.compile(r"(?:giá|price|tổng|khoảng)\s*$", re.I)
REASONS = ("unavailable", "duplicate_text", "has_link", "emoji_or_symbol_only", "too_short", "pii")
PII_TYPES = ("email", "phone", "number", "handle", "social")


def item_key(comment_id: str) -> str:
    """Stable opaque key, independent of input order and new IDs."""
    return "c" + hashlib.blake2b(comment_id.encode("utf-8"), digest_size=8).hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError(f"Missing CSV header in {path.name}")
        return list(reader)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_input_ids(source: Path) -> list[str]:
    if source.is_dir():
        snapshots = sorted(source.glob("????-??-??_preprocessing.csv"))
        files = [snapshots[-1]] if snapshots else sorted(source.glob("*.csv"))
    else:
        files = [source]
    if not files:
        raise ValueError(f"No CSV input files found in {source}")
    ids: set[str] = set()
    for path in files:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or "id" not in reader.fieldnames:
                raise ValueError(f"CSV has no id column: {path.name}")
            ids.update(row["id"].strip() for row in reader if row.get("id") and row["id"].strip())
    return sorted(ids)


def load_text_cache(cache_dir: Path) -> dict[str, str]:
    texts: dict[str, str] = {}
    for path in sorted(cache_dir.glob("*.csv")):
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not {"id", "text"}.issubset(reader.fieldnames):
                raise ValueError(f"Reader cache must have id,text columns: {path.name}")
            for row in reader:
                if row.get("id"):
                    # Prefer a nonempty value if duplicate caches contain the same ID.
                    if row["id"] not in texts or (not texts[row["id"]] and row.get("text")):
                        texts[row["id"]] = row.get("text", "")
    return texts


def resolve_texts(ids: list[str], settings: dict, logger) -> dict[str, str]:
    cache_dir = settings["paths"]["read_cache"]
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache = load_text_cache(cache_dir)
    pending = [comment_id for comment_id in ids if comment_id not in cache]
    if pending:
        scraper_settings = load_config(settings["paths"]["scraper_config"])
        key = _load_key()
        output = cache_dir / "filter_rehydrated.csv"
        is_new = not output.exists()
        with requests.Session() as session, output.open("a", encoding="utf-8-sig" if is_new else "utf-8", newline="") as stream:
            writer = csv.writer(stream)
            if is_new:
                writer.writerow(["id", "text"])
            size = scraper_settings["api_batch_size"]
            for start in range(0, len(pending), size):
                batch = pending[start:start + size]
                found = _fetch_texts(batch, key, scraper_settings, session)
                for comment_id in batch:
                    text = found.get(comment_id) or ""
                    cache[comment_id] = text
                    writer.writerow([comment_id, text])
                stream.flush()
        logger.info("Rehydrated %d IDs using the existing scraper reader", len(pending))
    return {comment_id: cache.get(comment_id, "") for comment_id in ids}


def normalized_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def word_count(text: str) -> int:
    return len(WORD_RE.findall(text))


def pii_types(text: str, settings: dict) -> list[str]:
    pii = settings["pii"]
    if not pii.get("enabled", True):
        return []
    kinds: set[str] = set()
    if pii.get("email", True) and EMAIL_RE.search(text):
        kinds.add("email")
    if pii.get("handle", True) and HANDLE_RE.search(text):
        kinds.add("handle")
    if pii.get("social", True) and (SOCIAL_RE.search(text) or any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I) for term in pii.get("social_markers", []))):
        kinds.add("social")
    if pii.get("number", True) and any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I) for term in pii.get("number_markers", [])):
        kinds.add("number")
    if pii.get("phone", True) or pii.get("number", True):
        min_digits = int(pii.get("min_digits", 9))
        for match in NUMBER_RE.finditer(text):
            raw = match.group()
            digits = re.sub(r"\D", "", raw)
            if len(digits) < min_digits:
                continue
            before = text[max(0, match.start() - 16):match.start()]
            after = text[match.end():match.end() + 12]
            if CURRENCY_AFTER_RE.match(after) or CURRENCY_BEFORE_RE.search(before):
                continue
            phone_like = (digits.startswith("0") and 9 <= len(digits) <= 11) or (digits.startswith("84") and 10 <= len(digits) <= 12) or (bool(re.search(r"[\s-]", raw)) and 9 <= len(digits) <= 12)
            if phone_like and pii.get("phone", True):
                kinds.add("phone")
            elif pii.get("number", True):
                kinds.add("number")
    return [kind for kind in PII_TYPES if kind in kinds]


def stage1_reason(text: str, seen_texts: set[str], settings: dict) -> tuple[str, list[str]]:
    if not text:
        return "unavailable", []
    normalized = normalized_text(text)
    if settings["deduplicate_text"]:
        if normalized in seen_texts:
            return "duplicate_text", pii_types(text, settings)
        seen_texts.add(normalized)
    types = pii_types(text, settings)
    if LINK_RE.search(text):
        return "has_link", types
    if not any(ch.isalpha() for ch in text):
        return "emoji_or_symbol_only", types
    if word_count(text) <= settings["min_words"]:
        return "too_short", types
    if types:
        return "pii", types
    return "", []


@lru_cache(maxsize=1)
def detector():
    return LanguageDetectorBuilder.from_languages(Language.VIETNAMESE, Language.ENGLISH).with_preloaded_language_models().build()


def lingua_result(text: str, settings: dict, model=None) -> tuple[bool, str]:
    model = model or detector()
    options = settings["lingua"]
    vi_conf = model.compute_language_confidence(text, Language.VIETNAMESE)
    has_diacritic = bool(VI_DIACRITIC_RE.search(text))
    if not has_diacritic and vi_conf < options["vi_min_conf"]:
        return False, "not_vietnamese"
    tokens = TOKEN_RE.findall(text)
    english = sum(model.compute_language_confidence(token, Language.ENGLISH) >= options["en_token_conf"] for token in tokens)
    if english >= options["min_en_tokens"]:
        return True, ""
    if options.get("allow_undiacritized_without_en", True) and not has_diacritic and vi_conf >= options["vi_min_conf"]:
        return True, ""
    return False, "no_english_evidence"


def percentile(values: list[int], fraction: float) -> float | None:
    if not values:
        return None
    sorted_values = sorted(values)
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return round(sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * (position - lower), 2)


def prefilter_summary(rows: list[dict[str, str]], word_counts: list[int]) -> dict:
    counts = Counter(row["stage1_reason"] for row in rows if row["stage1_reason"])
    remaining = len(rows)
    funnel = [{"stage": "input_ids", "n": remaining, "percent_input": 100.0 if rows else 0.0}]
    for reason in REASONS:
        remaining -= counts[reason]
        funnel.append({"stage": f"after_{reason}", "n": remaining, "percent_input": round(100 * remaining / len(rows), 2) if rows else 0.0})
    lingua_n = sum(row["lingua_pass"] == "1" for row in rows)
    funnel.append({"stage": "after_lingua", "n": lingua_n, "percent_input": round(100 * lingua_n / len(rows), 2) if rows else 0.0})
    type_counts = Counter(kind for row in rows for kind in row["pii_types"].split(";") if kind)
    dropped_types = Counter(kind for row in rows if row["stage1_reason"] == "pii" for kind in row["pii_types"].split(";") if kind)
    return {
        "funnel": funnel,
        "stage1_reasons": {reason: counts[reason] for reason in REASONS},
        "lingua_reasons": dict(Counter(row["lingua_reason"] for row in rows if row["lingua_reason"])),
        "regex_pii_types_detected": {kind: type_counts[kind] for kind in PII_TYPES},
        "regex_pii_dropped_by_type": {kind: dropped_types[kind] for kind in PII_TYPES},
        "word_count": {"n": len(word_counts), "min": min(word_counts) if word_counts else None, "q1": percentile(word_counts, .25), "median": percentile(word_counts, .5), "q3": percentile(word_counts, .75), "max": max(word_counts) if word_counts else None, "percent_le_5": round(100 * sum(n <= 5 for n in word_counts) / len(word_counts), 2) if word_counts else 0.0, "percent_le_10": round(100 * sum(n <= 10 for n in word_counts) / len(word_counts), 2) if word_counts else 0.0, "percent_le_15": round(100 * sum(n <= 15 for n in word_counts) / len(word_counts), 2) if word_counts else 0.0},
    }


def write_initial_report(settings: dict, summary: dict) -> None:
    target = settings["paths"]["report"]
    target.mkdir(parents=True, exist_ok=True)
    (target / "report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# Filter report", "", "## 1. Funnel", "", "| Stage | n | % of input |", "|---|---:|---:|"]
    lines += [f"| {item['stage']} | {item['n']} | {item['percent_input']:.2f} |" for item in summary["funnel"]]
    lines += ["", "## 2. Stage 1 and word counts", "", f"First-failure counts: {summary['stage1_reasons']}.", f"Regex PII drops by type: {summary['regex_pii_dropped_by_type']}; all PII detections including earlier failures: {summary['regex_pii_types_detected']}.", f"Available text word counts: {summary['word_count']}.", "", "## 3. Gold evaluation", "", "Gold set or votes not ready; no accuracy metrics yet.", ""]
    (target / "report.md").write_text("\n".join(lines), encoding="utf-8")


def run(settings: dict, input_override: Path | None, logger) -> dict:
    output = settings["paths"]["output"]
    if (output / "2_gold" / "sample.csv").exists() or (output / "3_batches" / "manifest.csv").exists():
        raise ValueError("Gold/export files already exist; archive or remove them before rerunning prefilter")
    source = input_override or settings["paths"]["input"]
    ids = read_input_ids(source)
    texts = resolve_texts(ids, settings, logger)
    keys = {item_key(comment_id): comment_id for comment_id in ids}
    if len(keys) != len(ids):
        raise ValueError("Opaque key collision; increase key digest length")
    seen_texts: set[str] = set()
    rows: list[dict[str, str]] = []
    candidates: list[dict[str, str]] = []
    counts: list[int] = []
    model = None
    for comment_id in ids:
        text = texts[comment_id]
        if text:
            counts.append(word_count(text))
        reason, types = stage1_reason(text, seen_texts, settings)
        passed, lingua_reason = False, ""
        if not reason:
            if model is None:
                model = detector()
            passed, lingua_reason = lingua_result(text, settings, model)
        key = item_key(comment_id)
        rows.append({"key": key, "id": comment_id, "stage1_reason": reason, "pii_types": ";".join(types), "lingua_pass": "" if reason else str(int(passed)), "lingua_reason": lingua_reason})
        if passed:
            candidates.append({"key": key, "id": comment_id, "text": text})
    folder = output / "1_prefilter"
    write_csv(folder / "prefilter.csv", ["key", "id", "stage1_reason", "pii_types", "lingua_pass", "lingua_reason"], rows)
    write_csv(folder / "candidates.csv", ["key", "id", "text"], candidates)
    summary = prefilter_summary(rows, counts)
    write_initial_report(settings, summary)
    logger.info("Prefilter: %d IDs, %d available, %d stage-1 pass, %d lingua pass", len(ids), len(ids) - summary["stage1_reasons"]["unavailable"], sum(not row["stage1_reason"] for row in rows), len(candidates))
    return summary
