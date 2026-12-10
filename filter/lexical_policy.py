"""Apply the ViGoMix lexical policy to stored voter answers without new LLM runs.

The policy was fixed after voting (2026-12-09). For each voted item:

* borrowing rule: if every English-evidence word is a listed borrowing, all
  voters' ``code_mixed`` becomes 0;
* AI rule: if the comment uses ``AI`` (exact case) in a mainly Vietnamese,
  non-shouted comment, all voters' ``code_mixed`` becomes 1.

The first run copies the voter folders to ``4_votes/before_lexical_policy/``.
Every run starts from that copy, so rerunning is idempotent. ``pii`` is never
changed. Changes are logged to ``4_votes/lexical_policy_adjustments.csv``.
"""
from __future__ import annotations

import csv
import re
import shutil
import unicodedata
from collections import Counter
from pathlib import Path

from .step1_prefilter import TOKEN_RE, read_csv, write_csv

NUCLEI = ("a e i o u y ai ao au ay eo eu ia ie iu oa oe oi oo ua ue ui uo uu uy ya ye "
          "ieu iua oai oao oay oeo uai uay uoi uou uya uye uyu yeu").split()
SYLLABLE_RE = re.compile(
    r"^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?("
    + "|".join(sorted(NUCLEI, key=len, reverse=True))
    + r")(ch|ng|nh|[cmnpt])?$")
# Vowel groups that can be written without any diacritic (level-tone syllables such
# as khen, xanh, khuya). "ue" is valid only after "qu", which the onset already covers.
ASCII_NUCLEI = "a e i o u y ai ao au ay eo ia iu oa oe oi oo ua ui uy oai oao oay oeo uay uya uyu".split()
ASCII_SYLLABLE_RE = re.compile(
    r"^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?("
    + "|".join(sorted(ASCII_NUCLEI, key=len, reverse=True))
    + r")(ch|ng|nh|[cmnpt])?$")
AI_RE = re.compile(r"(?<![^\W\d_])AI(?![^\W\d_])")
VOTE_FIELDS = ["key", "code_mixed", "pii"]
LOG_FIELDS = ["key", "batch", "voter", "old_code_mixed", "new_code_mixed", "rule"]


def has_vietnamese_letters(text: str) -> bool:
    """Any non-ASCII letter counts as Vietnamese orthography (incl. ĩ, ũ, đ)."""
    return any(ch.isalpha() and not ch.isascii() for ch in text)


def strip_diacritics(word: str) -> str:
    decomposed = unicodedata.normalize("NFD", word.lower().replace("đ", "d"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def build_vocabulary(texts) -> set[str]:
    """Undiacritized forms of every diacritized Vietnamese syllable seen in the texts."""
    vocabulary = set()
    for text in texts:
        for token in TOKEN_RE.findall(text):
            if not token.isascii():
                plain = strip_diacritics(token)
                if plain.isascii() and SYLLABLE_RE.match(plain):
                    vocabulary.add(plain)
    return vocabulary


def vietnamese_spelling(token: str, vocabulary: set[str] | None = None) -> bool:
    """True when an ASCII token reads as an undiacritized Vietnamese syllable.

    The token must have Vietnamese syllable shape. When a vocabulary is given,
    it must also either be a level-tone syllable that needs no diacritic or occur
    in the vocabulary as a real syllable with its diacritics removed.
    """
    word = re.sub(r"(.)\1{2,}", r"\1", token.lower())  # nhaaa -> nha
    candidates = [word]
    if len(word) >= 4 and word[-1] == word[-2]:
        candidates.append(word[:-1])  # nhaa -> nha
    return any(SYLLABLE_RE.match(w) and (vocabulary is None or w in vocabulary or ASCII_SYLLABLE_RE.match(w))
               for w in candidates)


def english_evidence(text: str, policy: dict, vocabulary: set[str] | None = None) -> set[str]:
    """Lower-cased words that may show English use, after removing names and abbreviations."""
    diacritics = has_vietnamese_letters(text)
    ignore = {w.lower() for w in policy["vietnamese_abbreviations"] + policy["names"]}
    ambiguous = {w.lower() for w in policy["english_if_diacritics"]}
    found = set()
    for token in TOKEN_RE.findall(text):
        word = token.lower()
        if not token.isascii() or word in ignore:
            continue
        if not vietnamese_spelling(token, vocabulary) or (diacritics and word in ambiguous):
            found.add(word)
    found.update(word.lower() for word in policy["count_as_english"]
                 if re.search(r"(?<![^\W\d_])" + re.escape(word) + r"(?![^\W\d_])", text))
    return found


def policy_label(text: str, policy: dict, vocabulary: set[str] | None = None) -> tuple[int | None, str]:
    """Return (forced code_mixed, rule name), or (None, '') when the models decide."""
    if AI_RE.search(text) and has_vietnamese_letters(text):
        shouted = sum(1 for word in TOKEN_RE.findall(text)
                      if word.isupper() and not word.isascii())
        if shouted < policy["shouting_words"]:
            return 1, "count_as_english"
    evidence = english_evidence(text, policy, vocabulary)
    borrowings = {w.lower() for w in policy["borrowings"]}
    if evidence and evidence <= borrowings:
        return 0, "borrowing_only"
    return None, ""


def _read_votes(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != VOTE_FIELDS:
            raise ValueError(f"{path} does not have header {','.join(VOTE_FIELDS)}")
        return list(reader)


def run(settings: dict, logger, dry_run: bool = False) -> dict:
    policy = settings["lexical_policy"]
    root = settings["paths"]["output"]
    votes_dir = root / "4_votes"
    backup = votes_dir / "before_lexical_policy"
    texts = {row["key"]: row["text"] for row in read_csv(root / "1_prefilter" / "candidates.csv")}
    for row in read_csv(root / "2_gold" / "annotator_A.csv"):
        texts.setdefault(row["key"], row["text"])
    lyrics = {row["key"] for row in read_csv(votes_dir / "lyrics_policy_adjustments.csv")} \
        if (votes_dir / "lyrics_policy_adjustments.csv").exists() else set()

    manifest = read_csv(root / "3_batches" / "manifest.csv")
    vocabulary = build_vocabulary(texts[row["key"]] for row in manifest)
    decisions: dict[str, tuple[int, str]] = {}
    for row in manifest:
        label, rule = policy_label(texts[row["key"]], policy, vocabulary)
        if label is None or (label == 1 and row["key"] in lyrics):
            continue  # lyrics-policy zeros are never overridden back to 1
        decisions[row["key"]] = (label, rule)

    if not dry_run and not backup.exists():
        backup.mkdir()
        for voter in settings["voters"]:
            shutil.copytree(votes_dir / voter, backup / voter)
        logger.info("Lexical policy: backed up original votes to %s", backup)
    source_root = backup if backup.exists() else votes_dir

    log_rows, changed = [], Counter()
    for voter in settings["voters"]:
        for path in sorted((source_root / voter).glob("batch_*.csv")):
            rows = _read_votes(path)
            for row in rows:
                decision = decisions.get(row["key"])
                if decision and row["code_mixed"] != str(decision[0]):
                    log_rows.append({"key": row["key"], "batch": path.stem, "voter": voter,
                                     "old_code_mixed": row["code_mixed"],
                                     "new_code_mixed": str(decision[0]), "rule": decision[1]})
                    changed[(voter, decision[1])] += 1
                    row["code_mixed"] = str(decision[0])
            if not dry_run:
                with (votes_dir / voter / path.name).open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=VOTE_FIELDS)
                    writer.writeheader()
                    writer.writerows(rows)
    if not dry_run:
        write_csv(votes_dir / "lexical_policy_adjustments.csv", LOG_FIELDS, log_rows)
    summary = {
        "items_forced_0": sum(1 for label, _ in decisions.values() if label == 0),
        "items_forced_1": sum(1 for label, _ in decisions.values() if label == 1),
        "labels_changed": dict(sorted((f"{voter}:{rule}", n) for (voter, rule), n in changed.items())),
    }
    logger.info("Lexical policy%s: %s", " (dry run)" if dry_run else "", summary)
    return summary
