"""Code-Mixing Index (CMI) and Switch-Point Fraction (SPF) for ViGoMix: reproducible, validated.

Token language identification (word level, deterministic):
  1. VnCoreNLP 1.2 (Vu et al., NAACL 2018 demo; RDRsegmenter word segmentation, Nguyen et al., LREC 2018)
     segments Vietnamese into words ("xin lỗi" = one word) and tags named entities. The jar and models are
     pinned to a repository commit and SHA-256 (corpus_metrics/vncorenlp/SHA256SUMS), run on a pinned Java through
     corpus_metrics/vncorenlp/ViGoMixAnnotate.java, one comment at a time so comment boundaries are exact.
     underthesea (pinned) is the alternative segmenter for the robustness check. A multi-syllable word merged
     across a name boundary ("Quốc Huy thực sự") is split where capitalization changes; a non-Vietnamese
     syllable inside a merged word becomes its own token.
  2. Each word gets one tag, rules applied in this order:
       skip  no letters (punctuation, numbers, emoji): not a token
       en    `count_as_english` words (AI)
       univ  listed names
       vi/en single letter: vi (teencode k, c, t, r, v), except I/i: en
       vi    conventional borrowings and Vietnamese abbreviations (the filter's lexical policy)
       univ  capitalized word inside a named entity, unless it is a common English word
             (wordfreq Zipf >= entity_en_zipf) that is not Vietnamese spelling
       vi    any non-ASCII or multi-syllable word
       en    `english_if_diacritics` words in a comment with diacritics
       vi/en Vietnamese spelling: vi; but a shape-only match (never seen diacritized in the corpus) is en
             when wordfreq says English uses it more than Vietnamese (gym -> en, khen -> vi)
       en    other words known in English (Zipf >= en_min_zipf); else univ (usernames, typos, other)
  3. Context: a vi-tagged ASCII word that is common in English (Zipf >= ambiguous_en_zipf) becomes en
     when its language neighbours are en and none is vi ("i love it").
CMI (Das & Gambäck, 2014):  100 * (1 - max(n_vi, n_en) / (n - u)); 0 when n == u
SPF (Pratapa et al., 2018): language switches between consecutive vi/en tokens / (n - u - 1)

Reproducibility: every setting lives in config.yaml (`code_mixing_metrics`, `lexical_policy`); installed
package versions must equal the pins; every run records SHA-256 of its inputs, models, word lists,
vocabulary and outputs in results/filter/cmi_spf.json. `--verify` rebuilds and compares byte for byte.

Setup:     bash corpus_metrics/vncorenlp/setup.sh   (Java + VnCoreNLP at the pinned commit + wrapper)
Commands:  python -m corpus_metrics cmi [--verify] [--segmenter underthesea] | cmisample [--verify] | cmivalidate
"""
from __future__ import annotations

import hashlib
import json
import platform
import os
import random
import re
import shutil
import statistics
import subprocess
import tempfile
from importlib import metadata
from pathlib import Path

from filter.lexical_policy import build_vocabulary, has_vietnamese_letters, vietnamese_spelling
from filter.step1_prefilter import read_csv, write_csv

TAGS = ("vi", "en", "univ")
PER_COMMENT_FIELDS = ["id", "tokens", "vi", "en", "univ", "switch_points", "cmi", "spf", "en_words", "univ_words"]
ANNOTATION_FIELDS = ["comment", "id", "token_no", "token", "label", "context"]
GUIDELINE = """# Token language annotation (ViGoMix CMI/SPF validation)

Fill `label` on every row with exactly one of:

- `vi`: a Vietnamese word, with or without diacritics, including teencode and abbreviations (k, ko, dc, vl)
  and conventional borrowings (ok, video, vid, game, clip, review, vlog, tivi, camera, top, hot, rap, MC)
- `en`: an English word used as English, including `AI` (artificial intelligence) and slang (bro, chill, vibe)
- `univ`: a proper name (person, place, brand, channel, title), a username, or a string that is neither
  Vietnamese nor English (another language, unreadable typo)

The full comment is in `context` on the comment's first row. Work alone; do not open the other annotator's
file or `auto_tags.csv`. If one row holds a name and a Vietnamese word together, choose the tag of the larger
part; if a Vietnamese word is split over two rows, label both parts `vi`.
"""


# ---------- provenance ----------

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_versions(cfg: dict) -> dict[str, str]:
    installed = {name: metadata.version(name) for name in cfg["pinned_packages"]}
    wrong = {n: f"installed {v}, pinned {cfg['pinned_packages'][n]}" for n, v in installed.items()
             if v != cfg["pinned_packages"][n]}
    if wrong:
        raise RuntimeError(f"Package versions differ from code_mixing_metrics.pinned_packages: {wrong}. "
                           "Install corpus_metrics/requirements.txt to reproduce the published numbers.")
    return installed


def model_files(segmenter: "Segmenter") -> dict[str, Path]:
    import wordfreq
    data = Path(wordfreq.__file__).parent / "data"
    files = segmenter.model_files()
    files.update({"wordfreq/large_en.msgpack.gz": data / "large_en.msgpack.gz",
                  "wordfreq/small_vi.msgpack.gz": data / "small_vi.msgpack.gz"})
    return files


# ---------- segmenters: text -> [(word, NER label)] ----------

class UndertheseaSegmenter:
    name = "underthesea"

    def __init__(self, cfg: dict):
        from underthesea import ner
        self._ner = ner

    def segment(self, texts: list[str]) -> list[list[tuple[str, str]]]:
        return [[(w, e) for w, _pos, _chunk, e in self._ner(t.replace("\n", " "))] for t in texts]

    def model_files(self) -> dict[str, Path]:
        import underthesea
        base = Path(underthesea.__file__).parent / "pipeline"
        return {"underthesea/" + str(p.relative_to(base)): p
                for sub in ("ner", "chunking", "pos_tag", "word_tokenize") for p in sorted((base / sub).rglob("*.bin"))}

    def describe(self) -> dict:
        return {"segmenter": "underthesea", "version": metadata.version("underthesea")}


class VnCoreNLPSegmenter:
    name = "vncorenlp"
    WRAPPER = Path(__file__).parent / "vncorenlp" / "ViGoMixAnnotate.java"
    SUMS = Path(__file__).parent / "vncorenlp" / "SHA256SUMS"

    def __init__(self, cfg: dict, root: Path):
        v = cfg["vncorenlp"]
        self.dir = root / v["dir"]
        self.build = root / v["build_dir"]
        self.java = self._find_java(v, root)
        self.heap = v["heap"]
        self.commit = v["commit"]
        self.tmp_root = root / "data"
        hint = "run: bash corpus_metrics/vncorenlp/setup.sh"
        if not self.java.exists():
            raise RuntimeError(f"Pinned Java not found at {self.java}; {hint}")
        version = subprocess.run([str(self.java), "-version"], capture_output=True, text=True).stderr
        found = re.search(r'version "([^"]+)"', version)
        if not found or found.group(1) != v["java_version"]:
            raise RuntimeError(f"Java {found.group(1) if found else '?'} found, pinned {v['java_version']}; {hint}")
        self.java_version = found.group(1)
        head = subprocess.run(["git", "-C", str(self.dir), "rev-parse", "HEAD"], capture_output=True, text=True)
        if head.returncode or head.stdout.strip() != self.commit:
            raise RuntimeError(f"{self.dir} is not at pinned commit {self.commit}; {hint}")
        self.pinned = {}
        for line in self.SUMS.read_text(encoding="utf-8").splitlines():
            digest, name = line.split(maxsplit=1)
            self.pinned[name.strip()] = digest
            if sha256(self.dir / name.strip()) != digest:
                raise RuntimeError(f"SHA-256 mismatch for {name.strip()}; {hint}")
        cls = self.build / "ViGoMixAnnotate.class"
        if not cls.exists() or cls.stat().st_mtime < self.WRAPPER.stat().st_mtime:
            self.build.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(self.java.parent / "javac"), "--release", "21", "-encoding", "UTF-8", "-cp",
                            str(self.dir / "VnCoreNLP-1.2.jar"), "-d", str(self.build), str(self.WRAPPER)], check=True)

    @staticmethod
    def _find_java(config: dict, root: Path) -> Path:
        java = os.environ.get("VIGOMIX_JAVA") or config.get("java")
        if java:
            return root / Path(java).expanduser()
        mise = shutil.which("mise")
        if mise:
            result = subprocess.run(
                [mise, "where", f"java@{config['java_distribution']}"],
                cwd=root, capture_output=True, text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                return Path(result.stdout.strip()) / "bin" / "java"
        raise RuntimeError(
            "Pinned Java is unavailable. Run bash corpus_metrics/vncorenlp/setup.sh "
            "or set VIGOMIX_JAVA to the Java 21.0.13 executable."
        )

    def segment(self, texts: list[str]) -> list[list[tuple[str, str]]]:
        # Comment text stays on the data disk (privacy rule): the temporary files live next to the corpus.
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.tmp_root, prefix=".vncorenlp_") as tmp:
            src, dst = Path(tmp) / "in.txt", Path(tmp) / "out.txt"
            src.write_text("".join(" ".join(t.split()) + "\n" for t in texts), encoding="utf-8")
            classpath = f"{self.dir / 'VnCoreNLP-1.2.jar'}{os.pathsep}{self.build}"
            subprocess.run([str(self.java), f"-Xmx{self.heap}", "-cp", classpath, "ViGoMixAnnotate", str(src), str(dst)],
                           check=True, capture_output=True, cwd=self.dir)
            lines = dst.read_text(encoding="utf-8").split("\n")[:len(texts)]
        if len(lines) != len(texts):
            raise RuntimeError("VnCoreNLP returned a different number of comments")
        out = []
        for line in lines:
            words = []
            for item in line.split("\t") if line else []:
                form, ner = item.split("\x1f")
                words.append((form if set(form) == {"_"} else form.replace("_", " "), ner))
            out.append(words)
        return out

    def model_files(self) -> dict[str, Path]:
        return {f"vncorenlp/{name}": self.dir / name for name in self.pinned}

    def describe(self) -> dict:
        return {"segmenter": "vncorenlp", "version": "1.2", "repository_commit": self.commit,
                "java": self.java_version, "wrapper_sha256": sha256(self.WRAPPER)}


# ---------- context ----------

class Context:
    def __init__(self, settings: dict, segmenter: str | None = None):
        self.settings = settings
        self.cfg = settings["code_mixing_metrics"]
        self.policy = settings["lexical_policy"]
        self.data = settings["paths"]["output"]
        self.results = settings["paths"]["report"]
        self.corpus_path = self.data / self.cfg["corpus"]
        self.ann = self.data / self.cfg["annotation_folder"]
        self.versions = check_versions(self.cfg)
        # Same vocabulary as the lexical policy: undiacritized forms of syllables seen in all voted texts.
        self.vocab_inputs = [self.data / "1_prefilter/candidates.csv", self.data / "2_gold/annotator_A.csv",
                             self.data / "3_batches/manifest.csv"]
        texts = {r["key"]: r["text"] for r in read_csv(self.vocab_inputs[0])}
        for r in read_csv(self.vocab_inputs[1]):
            texts.setdefault(r["key"], r["text"])
        self.vocabulary = build_vocabulary(texts[r["key"]] for r in read_csv(self.vocab_inputs[2]))
        lower = lambda key: {w.lower() for w in self.policy[key]}
        self.names = lower("names")
        self.vi_words = lower("borrowings") | lower("vietnamese_abbreviations")
        self.ambiguous = lower("english_if_diacritics")
        self.english = set(self.policy["count_as_english"])
        from wordfreq import zipf_frequency
        self._zipf = zipf_frequency
        name = segmenter or self.cfg["segmenter"]
        root = Path(__file__).resolve().parents[1]
        self.segmenter = VnCoreNLPSegmenter(self.cfg, root) if name == "vncorenlp" else UndertheseaSegmenter(self.cfg)

    def zipf(self, word: str, lang: str) -> float:
        return self._zipf(word, lang)

    def provenance(self) -> dict:
        config_used = {"code_mixing_metrics": self.cfg, "lexical_policy": self.policy}
        return {
            "python": platform.python_version(),
            "packages": self.versions,
            "segmenter": self.segmenter.describe(),
            "models_sha256": {k: sha256(p) for k, p in model_files(self.segmenter).items()},
            "config_sha256": sha256_text(json.dumps(config_used, sort_keys=True, ensure_ascii=False)),
            "inputs_sha256": {str(p.relative_to(self.data)): sha256(p) for p in [self.corpus_path] + self.vocab_inputs},
            "vocabulary_size": len(self.vocabulary),
            "vocabulary_sha256": sha256_text("\n".join(sorted(self.vocabulary))),
        }


# ---------- tagging ----------

def ascii_vietnamese(word: str, ctx: Context) -> bool:
    """Vietnamese spelling, except a shape-only match (never seen diacritized in the corpus) that
    English uses more than Vietnamese: gym -> False, khen/nha -> True."""
    if not vietnamese_spelling(word, ctx.vocabulary):
        return False
    lower = word.lower()
    return lower in ctx.vocabulary or ctx.zipf(lower, "en") <= ctx.zipf(lower, "vi")


def split_merged(pairs: list[tuple[str, str]], ctx: Context) -> list[tuple[str, str]]:
    out = []
    for word, ent in pairs:
        parts = word.split()
        if len(parts) == 1:
            out.append((word, ent))
            continue
        groups: list[list[str]] = []
        for part in parts:
            if groups and groups[-1][0][:1].isupper() == part[:1].isupper():
                groups[-1].append(part)
            else:
                groups.append([part])
        if len(groups) > 1 and len(groups[0]) == 1 and groups[0][0][:1].isupper():
            groups[1] = groups[0] + groups[1]  # "Nỗ lực": sentence-initial capital, not a name boundary
            groups.pop(0)
        for group in groups:
            capitalized = group[0][:1].isupper()
            group_ent = ("B-PER" if len(groups) > 1 and len(group) > 1 else ent) if capitalized else "O"
            if all(not p.isascii() or ascii_vietnamese(p, ctx) for p in group):
                out.append((" ".join(group), group_ent))
            else:
                out.extend((p, group_ent) for p in group)
    return out


def tag_word(word: str, ent: str, diacritics: bool, ctx: Context) -> str:
    cfg = ctx.cfg
    if not any(ch.isalpha() for ch in word):
        return "skip"
    lower = word.lower()
    if word in ctx.english:
        return "en"
    if lower in ctx.names:
        return "univ"
    if len(word) == 1:
        return "en" if lower == "i" else "vi"
    if lower in ctx.vi_words:
        return "vi"
    english_word = word.isascii() and ctx.zipf(lower, "en") >= cfg["entity_en_zipf"] \
        and not vietnamese_spelling(word, ctx.vocabulary)
    if ent != "O" and word[:1].isupper() and not english_word:
        return "univ"
    if not word.isascii() or " " in word:
        return "vi"
    if diacritics and lower in ctx.ambiguous:
        return "en"
    if vietnamese_spelling(word, ctx.vocabulary):
        return "vi" if ascii_vietnamese(word, ctx) else "en"
    return "en" if ctx.zipf(lower, "en") >= cfg["en_min_zipf"] else "univ"


def resolve_ambiguous(tagged: list[tuple[str, str]], ctx: Context) -> list[tuple[str, str]]:
    out = list(tagged)
    for i, (w, t) in enumerate(tagged):
        if t != "vi" or not w.isascii() or " " in w or len(w) == 1 or w.lower() in ctx.vi_words \
                or ctx.zipf(w.lower(), "en") < ctx.cfg["ambiguous_en_zipf"]:
            continue
        neighbours = [tagged[j][1] for j in (i - 1, i + 1) if 0 <= j < len(tagged) and tagged[j][1] != "univ"]
        if neighbours and all(n == "en" for n in neighbours):
            out[i] = (w, "en")
    return out


def tag_texts(texts: list[str], ctx: Context) -> list[list[tuple[str, str]]]:
    """Tag many comments with one segmenter run (one JVM start for VnCoreNLP)."""
    out = []
    for text, pairs in zip(texts, ctx.segmenter.segment(texts)):
        diacritics = has_vietnamese_letters(text)
        tagged = [(w, tag_word(w, e, diacritics, ctx)) for w, e in split_merged(pairs, ctx)]
        out.append(resolve_ambiguous([(w, t) for w, t in tagged if t != "skip"], ctx))
    return out


def tag_text(text: str, ctx: Context) -> list[tuple[str, str]]:
    return tag_texts([text], ctx)[0]


# ---------- metrics ----------

def cmi_spf(tags: list[str]) -> tuple[float, float, int]:
    langs = [t for t in tags if t in ("vi", "en")]
    if not langs:
        return 0.0, 0.0, 0
    cmi = 100 * (1 - max(langs.count("vi"), langs.count("en")) / len(langs))
    switches = sum(a != b for a, b in zip(langs, langs[1:]))
    return cmi, (switches / (len(langs) - 1) if len(langs) > 1 else 0.0), switches


def mean_sd(values) -> dict:
    values = list(values)
    return {"mean": round(statistics.fmean(values), 4), "sd": round(statistics.stdev(values), 4),
            "median": round(statistics.median(values), 4)}


def _per_comment(ctx: Context, logger) -> list[dict]:
    rows = []
    corpus = read_csv(ctx.corpus_path)
    logger.info("CMI: tagging %d comments with %s", len(corpus), ctx.segmenter.name)
    for r, tagged in zip(corpus, tag_texts([r["text"] for r in corpus], ctx)):
        tags = [t for _, t in tagged]
        cmi, spf, switches = cmi_spf(tags)
        rows.append({"id": r["id"], "tokens": len(tags), "vi": tags.count("vi"), "en": tags.count("en"),
                     "univ": tags.count("univ"), "switch_points": switches, "cmi": f"{cmi:.4f}", "spf": f"{spf:.4f}",
                     "en_words": " ".join(w for w, t in tagged if t == "en"),
                     "univ_words": " ".join(w for w, t in tagged if t == "univ")})
    return rows


def _corpus_stats(rows: list[dict]) -> dict:
    num = lambda k: [float(r[k]) for r in rows]
    vi, en = sum(num("vi")), sum(num("en"))
    return {"comments": len(rows), "cmi": mean_sd(num("cmi")), "spf": mean_sd(num("spf")),
            "tokens": mean_sd(num("tokens")), "en_tokens": mean_sd(num("en")),
            "switch_points": mean_sd(num("switch_points")),
            "en_share_pooled_percent": round(100 * en / (vi + en), 2),
            "cmi_distribution_percent": {f"{lo}-{hi}": round(100 * sum(lo <= c < hi for c in num("cmi")) / len(rows), 2)
                                         for lo, hi in ((0, 5), (5, 10), (10, 20), (20, 30), (30, 51))}}


def _save_json(ctx: Context, key: str, value: dict) -> None:
    path = ctx.results / "cmi_spf.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data[key] = value
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def compute(settings: dict, logger, verify: bool = False, segmenter: str | None = None) -> dict:
    """Main run (configured segmenter) -> key final_corpus; another segmenter -> key robustness_<name>."""
    ctx = Context(settings, segmenter)
    main = ctx.segmenter.name == ctx.cfg["segmenter"]
    key = "final_corpus" if main else f"robustness_{ctx.segmenter.name}"
    out = ctx.results / ("cmi_spf_per_comment.csv" if main else f"cmi_spf_per_comment_{ctx.segmenter.name}.csv")
    rows = _per_comment(ctx, logger)
    if verify:
        tmp = out.with_name("." + out.name + ".verify")
        write_csv(tmp, PER_COMMENT_FIELDS, rows)
        same = out.exists() and sha256(tmp) == sha256(out)
        tmp.unlink()
        recorded = json.loads((ctx.results / "cmi_spf.json").read_text(encoding="utf-8")).get(key, {})
        same_stats = recorded.get("statistics") == _corpus_stats(rows)
        logger.info("CMI verify (%s): per-comment file %s, statistics %s", ctx.segmenter.name,
                    "IDENTICAL" if same else "DIFFERENT", "IDENTICAL" if same_stats else "DIFFERENT")
        if not (same and same_stats):
            raise RuntimeError("Rebuild differs from the saved CMI/SPF results")
        return recorded
    write_csv(out, PER_COMMENT_FIELDS, rows)
    result = {"method": f"word-level token LID: {ctx.segmenter.name} word segmentation + NER, wordfreq, lexical policy",
              "statistics": _corpus_stats(rows), "provenance": ctx.provenance()}
    result["provenance"]["output_sha256"] = {out.name: sha256(out)}
    if not main:
        main_file = ctx.results / "cmi_spf_per_comment.csv"
        if main_file.exists():
            base = {r["id"]: r for r in read_csv(main_file)}
            pairs = [(base[r["id"]], r) for r in rows if r["id"] in base]
            diff = lambda k: [abs(float(a[k]) - float(b[k])) for a, b in pairs]
            result["agreement_with_main"] = {
                "comments": len(pairs),
                "cmi_pearson": round(statistics.correlation([float(a["cmi"]) for a, _ in pairs], [float(b["cmi"]) for _, b in pairs]), 4),
                "spf_pearson": round(statistics.correlation([float(a["spf"]) for a, _ in pairs], [float(b["spf"]) for _, b in pairs]), 4),
                "cmi_mean_abs_diff": round(statistics.fmean(diff("cmi")), 4),
                "spf_mean_abs_diff": round(statistics.fmean(diff("spf")), 4),
                "same_en_word_count_percent": round(100 * sum(int(a["en"]) == int(b["en"]) for a, b in pairs) / len(pairs), 2)}
    _save_json(ctx, key, result)
    s = result["statistics"]
    logger.info("CMI (%s) %.2f ± %.2f, SPF %.4f ± %.4f over %d comments", ctx.segmenter.name, s["cmi"]["mean"],
                s["cmi"]["sd"], s["spf"]["mean"], s["spf"]["sd"], s["comments"])
    return result


# ---------- human validation ----------

def _annotation_rows(ctx: Context) -> tuple[list[dict], list[dict]]:
    corpus = read_csv(ctx.corpus_path)
    chosen = random.Random(ctx.cfg["seed"]).sample(corpus, ctx.cfg["sample_size"])
    rows, auto = [], []
    for c, (r, tagged) in enumerate(zip(chosen, tag_texts([r["text"] for r in chosen], ctx)), 1):
        for i, (w, t) in enumerate(tagged, 1):
            rows.append({"comment": c, "id": r["id"], "token_no": i, "token": w, "label": "",
                         "context": r["text"].replace("\n", " ") if i == 1 else ""})
            auto.append({"id": r["id"], "token_no": i, "token": w, "auto": t})
    return rows, auto


def make_sample(settings: dict, logger, verify: bool = False) -> None:
    ctx = Context(settings)
    rows, auto = _annotation_rows(ctx)
    key = lambda rs: [(str(r["id"]), str(r["token_no"]), r["token"]) for r in rs]
    if verify or (ctx.ann / "annotator_A.csv").exists():
        existing = {n: key(read_csv(ctx.ann / n)) for n in ("annotator_A.csv", "annotator_B.csv", "auto_tags.csv")}
        stored_auto = [r["auto"] for r in read_csv(ctx.ann / "auto_tags.csv")]
        ok = all(v == key(rows) for v in existing.values()) and stored_auto == [r["auto"] for r in auto]
        logger.info("Token sample rebuild: %s", "IDENTICAL to the stored files" if ok else "DIFFERENT")
        if not ok:
            raise RuntimeError(f"Rebuilt token sample differs from {ctx.ann}")
        return
    for name in ("annotator_A.csv", "annotator_B.csv"):
        write_csv(ctx.ann / name, ANNOTATION_FIELDS, rows)
    write_csv(ctx.ann / "auto_tags.csv", ["id", "token_no", "token", "auto"], auto)
    (ctx.ann / "GUIDELINE.md").write_text(GUIDELINE, encoding="utf-8")
    logger.info("Token sample: %d tokens from %d comments in %s", len(rows), ctx.cfg["sample_size"], ctx.ann)


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(t) / n) * (b.count(t) / n) for t in TAGS)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def validate(settings: dict, logger) -> dict:
    cfg = settings["code_mixing_metrics"]
    ann = settings["paths"]["output"] / cfg["annotation_folder"]
    A, B, auto = (read_csv(ann / n) for n in ("annotator_A.csv", "annotator_B.csv", "auto_tags.csv"))
    if [(r["id"], r["token_no"]) for r in A] != [(r["id"], r["token_no"]) for r in B]:
        raise ValueError("annotator_A.csv and annotator_B.csv rows differ; do not reorder or delete rows")
    a = [r["label"].strip().lower() for r in A]
    b = [r["label"].strip().lower() for r in B]
    bad = [i for i, (x, y) in enumerate(zip(a, b)) if x not in TAGS or y not in TAGS]
    if bad:
        raise ValueError(f"{len(bad)} rows lack a valid label (vi/en/univ); first at CSV line {bad[0] + 2}")
    adj = ann / "disagreements.csv"
    disagreements = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    agreement = round(100 * (1 - len(disagreements) / len(a)), 2)
    if not adj.exists():
        write_csv(adj, ["row", "id", "token_no", "token", "label_A", "label_B", "final_label"],
                  [{"row": i, "id": A[i]["id"], "token_no": A[i]["token_no"], "token": A[i]["token"],
                    "label_A": a[i], "label_B": b[i], "final_label": ""} for i in disagreements])
    final = {int(r["row"]): r["final_label"].strip().lower() for r in read_csv(adj)}
    if set(final) != set(disagreements):
        raise ValueError(f"{adj.name} does not match the current labels; delete it and rerun")
    if any(v not in TAGS for v in final.values()):
        logger.info("Token agreement %.2f%%, kappa %.4f; fill final_label in %s and rerun",
                    agreement, kappa(a, b), adj)
        return {}
    gold = [final.get(i, x) for i, x in enumerate(a)]
    system = [r["auto"] for r in auto]
    per_class = {}
    for t in TAGS:
        tp = sum(g == t and s == t for g, s in zip(gold, system))
        p, r = tp / max(1, system.count(t)), tp / max(1, gold.count(t))
        per_class[t] = {"precision": round(100 * p, 2), "recall": round(100 * r, 2),
                        "f1": round(200 * p * r / (p + r), 2) if p + r else 0.0, "gold_count": gold.count(t)}
    comments: dict[str, tuple[list, list]] = {}
    for row, g, s in zip(A, gold, system):
        comments.setdefault(row["id"], ([], []))
        comments[row["id"]][0].append(g)
        comments[row["id"]][1].append(s)
    human = [cmi_spf(g) for g, _ in comments.values()]
    machine = [cmi_spf(s) for _, s in comments.values()]
    result = {"tokens": len(gold), "comments": len(comments),
              "annotator_agreement_percent": agreement, "annotator_kappa": round(kappa(a, b), 4),
              "adjudicated": len(disagreements),
              "tagger_accuracy_percent": round(100 * sum(g == s for g, s in zip(gold, system)) / len(gold), 2),
              "tagger_kappa_vs_gold": round(kappa(gold, system), 4), "tagger_per_class": per_class,
              "sample_cmi_human": mean_sd(h[0] for h in human), "sample_cmi_tagger": mean_sd(m[0] for m in machine),
              "sample_spf_human": mean_sd(h[1] for h in human), "sample_spf_tagger": mean_sd(m[1] for m in machine),
              "cmi_mean_abs_error": round(statistics.fmean(abs(h[0] - m[0]) for h, m in zip(human, machine)), 4),
              "cmi_pearson": round(statistics.correlation([h[0] for h in human], [m[0] for m in machine]), 4),
              "spf_pearson": round(statistics.correlation([h[1] for h in human], [m[1] for m in machine]), 4),
              "files_sha256": {n: sha256(ann / n) for n in
                               ("annotator_A.csv", "annotator_B.csv", "auto_tags.csv", "disagreements.csv")}}
    path = settings["paths"]["report"] / "cmi_spf.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data["validation"] = result
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Token gold: annotators kappa %.4f; tagger accuracy %.2f%%; CMI human %.2f vs tagger %.2f",
                result["annotator_kappa"], result["tagger_accuracy_percent"],
                result["sample_cmi_human"]["mean"], result["sample_cmi_tagger"]["mean"])
    return result
