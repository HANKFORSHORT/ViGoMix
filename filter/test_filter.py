"""Synthetic, privacy-safe checks for the four manual filter stages."""
from __future__ import annotations

import csv
import json
import logging
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest

from filter.__main__ import load_settings
from filter.step1_prefilter import (item_key, lingua_result, pii_types, read_csv,
                                    run, stage1_reason, write_csv)
from filter.step2_gold import agree, cohen_kappa, make_gold_sample
from filter.step3_export import export, package
from filter.step4_votes import (bootstrap_f1, confusion, fleiss_kappa, majority,
                                pii_decision, validate_votes, votes)


@pytest.fixture
def settings(tmp_path):
    config = deepcopy(load_settings(Path(__file__).parent / "config.yaml"))
    config["paths"] = {"input": tmp_path / "raw", "read_cache": tmp_path / "cache", "output": tmp_path / "filtered", "report": tmp_path / "results", "scraper_config": Path(__file__).parent.parent / "scraper" / "config.yaml", "prompt": Path(__file__).parent / "prompt.md", "log": tmp_path / "filter.log"}
    config["min_words"] = 2
    config["gold_size"] = 4
    config["batch_size"] = 2
    config["bootstrap_samples"] = 20
    return config


def test_heuristic_order_and_original_text(settings):
    seen = set()
    assert stage1_reason("", seen, settings)[0] == "unavailable"
    assert stage1_reason("😊 !!! 123", seen, settings)[0] == "emoji_or_symbol_only"
    assert stage1_reason("hai từ", seen, settings)[0] == "too_short"
    assert stage1_reason("This sentence has http://example.com/page in it", seen, settings)[0] == "has_link"
    assert stage1_reason("This sentence has abc.com/page in it", seen, settings)[0] == "has_link"
    value = "Em đang chạy deadline hôm nay thật là gấp quá trời."
    assert stage1_reason(value, seen, settings)[0] == ""
    assert stage1_reason(" em  đang chạy DEADLINE hôm nay thật là gấp quá trời. ", seen, settings)[0] == "duplicate_text"
    assert value == "Em đang chạy deadline hôm nay thật là gấp quá trời."


@pytest.mark.parametrize("value,kind", [
    ("Nhắn abc@gmail.com cho mình nhé hôm nay.", "email"),
    ("Nhắn abc @ gmail . com cho mình nhé hôm nay.", "email"),
    ("Nhắn abc(at)gmail.com cho mình nhé hôm nay.", "email"),
    ("Nhắn 0912345678 cho mình nhé hôm nay.", "phone"),
    ("Nhắn +84 912 345 678 cho mình nhé hôm nay.", "phone"),
    ("Nhắn 84-912-345-678 cho mình nhé hôm nay.", "phone"),
    ("Nhắn 123 456 789 cho mình nhé hôm nay.", "phone"),
    ("Số tài khoản là 123456789 hôm nay.", "number"),
    ("Bạn @privateperson đang chờ mình hôm nay.", "handle"),
    ("Nhắn fb.com/privateperson cho mình nhé.", "social"),
    ("Gửi zalo cho mình ngay nhé.", "social"),
    ("Mình nhắn ig: privateperson hôm nay.", "social"),
    ("Mình gửi số tk cho bạn nhé.", "number"),
    ("Mình có cccd mới rồi nhé.", "number"),
])
def test_pii_positive(value, kind, settings):
    assert kind in pii_types(value, settings)
    assert stage1_reason(value, set(), settings)[0] != ""


@pytest.mark.parametrize("value", [
    "Năm 2024 mình học rất nhiều điều mới.",
    "Giá 150k hoặc 1.500.000đ cũng được.",
    "Đến lúc 3:45 để xem Sơn Tùng M-TP nhé.",
    "Ca sĩ Sơn Tùng M-TP vừa hát bài mới.",
    "Video này có 123456789 lượt xem rồi nhé.",
])
def test_pii_negative(value, settings):
    assert pii_types(value, settings) == []


def test_lingua_high_recall(settings):
    assert lingua_result("deadline gấp quá trời", settings)[0]
    assert lingua_result("ban nay dep qua", settings)[0]
    assert lingua_result("đi Vincom chơi", settings)[0]
    assert not lingua_result("This video is entirely in English and nothing else", settings)[0]


def test_keys_stable_and_metrics():
    assert item_key("id-1") == item_key("id-1")
    assert item_key("id-1") != item_key("id-2")
    assert majority([1, 1, 0]) == 1
    assert majority([0, 0, 1]) == 0
    assert pii_decision([1, 0, 0], "any")
    assert not pii_decision([1, 0, 0], "majority")
    assert pii_decision([1, 1, 0], "majority")
    matrix = confusion([1, 1, 0, 0], [1, 0, 1, 0])
    assert (matrix["TP"], matrix["FP"], matrix["FN"], matrix["TN"]) == (1, 1, 1, 1)
    assert (matrix["Accuracy"], matrix["Precision"], matrix["Recall"], matrix["F1"]) == (50, 50, 50, 50)
    assert len(bootstrap_f1([1, 0], [1, 0], 20, 7)) == 2
    agreement, kappa = cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0])
    assert agreement == .75 and kappa == .5
    assert fleiss_kappa([[1, 1, 1], [0, 0, 0], [1, 1, 0], [0, 1, 0]]) == pytest.approx(1 / 3)


def test_vote_validation(settings):
    root = settings["paths"]["output"] / "4_votes"
    manifest = [{"batch": "batch_001", "key": "c1"}, {"batch": "batch_001", "key": "c2"}]
    for voter in settings["voters"]:
        (root / voter).mkdir(parents=True)
    (root / "gpt_6_2_sol" / "batch_001.csv").write_text("key,code_mixed,pii\nc1,1,0\nc1,0,0\nc2,1,0\nc3,1,0\n", encoding="utf-8")
    (root / "claude_5_5_sonnet" / "batch_001.csv").write_text("key,label,pii\nc1,1,0\n", encoding="utf-8")
    (root / "gemini_hydrogen" / "batch_001.csv").write_text("key,code_mixed,pii\nc1,maybe,0\nc2,0,0\n", encoding="utf-8")
    accepted, issues, missing = validate_votes(settings, manifest, logging.getLogger("test"), write_issues=False)
    assert accepted["gpt_6_2_sol"] == {"c2": (1, 0)}
    assert accepted["claude_5_5_sonnet"] == {}
    assert accepted["gemini_hydrogen"] == {"c2": (0, 0)}
    assert {issue["problem"] for issue in issues} >= {"conflicting_duplicate", "unknown_key", "wrong_header", "invalid_value", "missing"}
    assert missing["gpt_6_2_sol"] == {"c1"}


def test_end_to_end_synthetic(settings):
    raw = settings["paths"]["input"]
    cache = settings["paths"]["read_cache"]
    records = {
        "id-001": "Em đang chạy deadline gấp quá trời hôm nay thật luôn ấy.",
        "id-002": "ban nay dep qua, minh thay rat vui\nva muon check them",
        "id-003": "This comment is entirely English and has many ordinary words.",
        "id-004": "Hôm nay tôi đi học ở trường và rất vui luôn.",
        "id-005": "Mình nhắn zalo cho bạn ngày mai nhé.",
    }
    write_csv(raw / "sample.csv", ["id"], [{"id": key} for key in records])
    write_csv(cache / "sample.csv", ["id", "text"], [{"id": key, "text": value} for key, value in records.items()])
    logger = logging.getLogger("test")
    summary = run(settings, None, logger)
    assert summary["stage1_reasons"]["pii"] == 1
    pre = read_csv(settings["paths"]["output"] / "1_prefilter" / "prefilter.csv")
    candidates = read_csv(settings["paths"]["output"] / "1_prefilter" / "candidates.csv")
    assert all(row["text"] == records[row["id"]] for row in candidates)
    assert all(row["id"] != "id-005" for row in candidates)
    make_gold_sample(settings, logger)
    folder = settings["paths"]["output"] / "2_gold"
    for name in ("annotator_A.csv", "annotator_B.csv"):
        rows = read_csv(folder / name)
        for row in rows:
            row["label"] = "1" if "deadline" in row["text"] or "check" in row["text"] else "0"
        if name == "annotator_B.csv":
            rows[0]["label"] = "0" if rows[0]["label"] == "1" else "1"
        write_csv(folder / name, ["key", "text", "label"], rows)
    agreement = agree(settings, logger)
    assert agreement["disagreements"] == 1 and not (folder / "gold.csv").exists()
    disagreements = read_csv(folder / "disagreements.csv")
    disagreements[0]["final_label"] = disagreements[0]["label_A"]
    write_csv(folder / "disagreements.csv", ["key", "text", "label_A", "label_B", "final_label"], disagreements)
    agree(settings, logger)
    assert (folder / "gold.csv").exists()
    export(settings, logger)
    manifest = read_csv(settings["paths"]["output"] / "3_batches" / "manifest.csv")
    assert len({row["key"] for row in manifest}) == 4
    assert all("id-00" not in path.read_text(encoding="utf-8") for path in (settings["paths"]["output"] / "3_batches").glob("*.md"))
    assert all(records["id-005"] not in path.read_text(encoding="utf-8") for path in (settings["paths"]["output"] / "3_batches").glob("*.md"))
    for voter in settings["voters"]:
        for batch in {row["batch"] for row in manifest}:
            rows = []
            for item in manifest:
                if item["batch"] == batch:
                    comment = next(row for row in pre if row["key"] == item["key"])
                    text = records[comment["id"]]
                    rows.append({"key": item["key"], "code_mixed": int("deadline" in text or "check" in text), "pii": int(voter == "gpt_6_2_sol" and "deadline" in text)})
            write_csv(settings["paths"]["output"] / "4_votes" / voter / f"{batch}.csv", ["key", "code_mixed", "pii"], rows)
    report = votes(settings, logger)
    final_text = read_csv(settings["paths"]["output"] / "id_readed" / f"{settings['run_name']}.csv")
    assert all(row["text"] == records[row["id"]] for row in final_text)
    assert all("deadline" not in row["text"] for row in final_text)
    assert report["llm_pii"]["dropped"] >= 1
    assert report["gold"]["size"] == 4
    report_text = (settings["paths"]["report"] / "report.md").read_text(encoding="utf-8")
    report_json = (settings["paths"]["report"] / "report.json").read_text(encoding="utf-8")
    for text in records.values():
        assert text not in report_text and text not in report_json
    json.loads(report_json)



def test_package_includes_unlabeled_gold_rejects(settings):
    settings["gold_size"] = 2
    raw = settings["paths"]["input"]
    cache = settings["paths"]["read_cache"]
    records = {
        "id-vietnamese": "Em đang chạy deadline gấp quá trời hôm nay thật luôn ấy.",
        "id-english": "This video is entirely in English and nothing else.",
    }
    write_csv(raw / "input.csv", ["id"], [{"id": key} for key in records])
    write_csv(cache / "cache.csv", ["id", "text"], [{"id": key, "text": value} for key, value in records.items()])
    logger = logging.getLogger("test")
    run(settings, None, logger)
    make_gold_sample(settings, logger)
    gold_dir = settings["paths"]["output"] / "2_gold"
    assert not (gold_dir / "gold.csv").exists()
    assert {row["stratum"] for row in read_csv(gold_dir / "sample.csv")} == {"pass", "reject"}

    archive_path = package(settings, logger)
    manifest = read_csv(settings["paths"]["output"] / "3_batches" / "manifest.csv")
    assert {row["key"] for row in manifest} == {item_key(key) for key in records}
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert {"README.md", "manifest.csv", "labeling_rules.md"} <= names
        assert {f"batches/{batch}.md" for batch in {row["batch"] for row in manifest}} <= names
        assert all(comment_id not in archive.read("README.md").decode("utf-8") for comment_id in records)
        assert all(comment_id not in archive.read("manifest.csv").decode("utf-8") for comment_id in records)


def test_missing_export_partial_and_no_gold(settings):
    raw = settings["paths"]["input"]
    cache = settings["paths"]["read_cache"]
    original = "Em đang chạy deadline gấp quá trời hôm nay thật luôn ấy."
    write_csv(raw / "one.csv", ["id"], [{"id": "id-101"}])
    write_csv(cache / "one.csv", ["id", "text"], [{"id": "id-101", "text": original}])
    logger = logging.getLogger("test")
    run(settings, None, logger)
    export(settings, logger)
    manifest_path = settings["paths"]["output"] / "3_batches" / "manifest.csv"
    first = read_csv(manifest_path)[0]
    for voter in ("gpt_6_2_sol", "claude_5_5_sonnet"):
        write_csv(settings["paths"]["output"] / "4_votes" / voter / f"{first['batch']}.csv", ["key", "code_mixed", "pii"], [{"key": first["key"], "code_mixed": 1, "pii": 0}])
    unresolved = votes(settings, logger)
    assert unresolved["voter_behavior"]["unresolved"] == 1
    assert read_csv(settings["paths"]["output"] / "id" / f"{settings['run_name']}.csv") == []
    export(settings, logger, "gemini_hydrogen")
    assert len(read_csv(manifest_path)) == 2
    partial = votes(settings, logger, allow_partial=True)
    assert partial["voter_behavior"]["partial_agree"] == 1
    assert read_csv(settings["paths"]["output"] / "id_readed" / f"{settings['run_name']}.csv")[0]["text"] == original
    assert "No gold.csv yet" in (settings["paths"]["report"] / "report.md").read_text(encoding="utf-8")


def test_reader_key_environment_and_legacy_fallback(monkeypatch, tmp_path):
    from scraper import read

    config_path = tmp_path / "legacy.yaml"
    config_path.write_text("api_key: local_test_key\n", encoding="utf-8")
    monkeypatch.setattr(read, "OLD_KEY_CONFIG", config_path)
    monkeypatch.setenv("YOUTUBE_API_KEY", "environment_test_key")
    assert read._load_key() == "environment_test_key"
    monkeypatch.delenv("YOUTUBE_API_KEY")
    assert read._load_key() == "local_test_key"
    config_path.unlink()
    with pytest.raises(ValueError, match="YOUTUBE_API_KEY"):
        read._load_key()


def test_lexical_policy_labels():
    from filter.lexical_policy import build_vocabulary, policy_label
    policy = load_settings(Path(__file__).parent / "config.yaml")["lexical_policy"]
    vocabulary = build_vocabulary(["bạn mình thấy vui lắm", "sợ thật"])
    assert policy_label("Chị review đi, so true luôn", policy, vocabulary) == (None, "")  # 'true' is not Vietnamese
    assert policy_label("Chị review đi, khen thật", policy, vocabulary) == (0, "borrowing_only")  # 'khen' needs no diacritic
    assert policy_label("Chị review áo chống nắng đi ạ", policy) == (0, "borrowing_only")
    assert policy_label("xem vlog ban minh thay vui lam", policy) == (0, "borrowing_only")
    assert policy_label("Mình dùng AI để học bài", policy) == (1, "count_as_english")
    assert policy_label("BIẾT BỐ MÀY LÀ AI KHÔNG", policy) == (None, "")
    assert policy_label("Mình review cái này bằng iPhone", policy) == (0, "borrowing_only")  # names ignored
    assert policy_label("Hi chị, review giúp em", policy) == (None, "")  # 'hi' is English here
    assert policy_label("Hôm nay trời đẹp quá ko bt đi đâu", policy) == (None, "")  # no evidence: models decide


def test_lexical_policy_is_idempotent_and_keeps_pii(settings, tmp_path):
    from filter.lexical_policy import run as apply_policy
    root = settings["paths"]["output"]
    write_csv(root / "1_prefilter" / "candidates.csv", ["key", "id", "text"],
              [{"key": "c1", "id": "i1", "text": "Chị review áo đi ạ"},
               {"key": "c2", "id": "i2", "text": "Mình dùng AI mỗi ngày"},
               {"key": "c3", "id": "i3", "text": "nhạc chill quá trời"}])
    write_csv(root / "2_gold" / "annotator_A.csv", ["key", "text", "label"], [])
    write_csv(root / "3_batches" / "manifest.csv", ["batch", "key"],
              [{"batch": "batch_001", "key": key} for key in ("c1", "c2", "c3")])
    for voter in settings["voters"]:
        folder = root / "4_votes" / voter
        folder.mkdir(parents=True)
        (folder / "batch_001.csv").write_text("key,code_mixed,pii\r\nc1,1,1\r\nc2,0,0\r\nc3,1,0\r\n", encoding="utf-8")
    logger = logging.getLogger("test")
    first = apply_policy(settings, logger)
    second = apply_policy(settings, logger)
    assert first == second
    for voter in settings["voters"]:
        assert (root / "4_votes" / voter / "batch_001.csv").read_bytes() == b"key,code_mixed,pii\r\nc1,0,1\r\nc2,1,0\r\nc3,1,0\r\n"
        assert (root / "4_votes" / "before_lexical_policy" / voter / "batch_001.csv").read_bytes().startswith(b"key,code_mixed,pii\r\nc1,1,1")


def test_weighted_test_gold_metrics():
    from filter.test_gold import _weighted
    rows = [{"stratum": "final", "weight": 5.0, "label": 1}, {"stratum": "final", "weight": 5.0, "label": 0},
            {"stratum": "vote_negative", "weight": 10.0, "label": 1}, {"stratum": "vote_negative", "weight": 10.0, "label": 0},
            {"stratum": "lingua_reject", "weight": 5.0, "label": 0}]
    values = _weighted(rows, lambda row: int(row["stratum"] == "final"))
    assert values["precision"] == pytest.approx(0.5)
    assert values["recall"] == pytest.approx(5 / 15)
    assert values["population"] == pytest.approx(35)


def test_test_gold_sampling_agreement_and_report(settings):
    from filter.step2_gold import agree as agree_folder
    from filter.test_gold import evaluate_test_gold, make_test_sample
    root = settings["paths"]["output"]
    settings["test_gold"] = {"folder": "2_gold_test", "seed": 1, "sizes": {"final": 2, "vote_negative": 2, "lingua_reject": 1}}
    texts = {f"id-{i}": f"Bình luận số {i} có review và chill" for i in range(10)}
    write_csv(settings["paths"]["read_cache"] / "c.csv", ["id", "text"], [{"id": k, "text": v} for k, v in texts.items()])
    pre = [{"key": f"c{i}", "id": f"id-{i}", "stage1_reason": "", "pii_types": "", "lingua_pass": "0" if i >= 8 else "1", "lingua_reason": ""} for i in range(10)]
    pre[7]["stage1_reason"] = "pii"
    write_csv(root / "1_prefilter" / "prefilter.csv", list(pre[0]), pre)
    write_csv(root / "2_gold" / "sample.csv", ["key", "stratum", "weight"], [{"key": "c0", "stratum": "pass", "weight": 1}])
    merged = [{"key": f"c{i}", "ensemble": "1" if i < 4 else "0", "pii_decision": "1" if i == 6 else "0"} for i in range(8)]
    write_csv(root / "4_votes" / "votes_merged.csv", ["key", "ensemble", "pii_decision"], merged)
    write_csv(root / "id" / f"{settings['run_name']}.csv", ["id"], [{"id": f"id-{i}"} for i in range(4)])
    logger = logging.getLogger("test")
    counts = make_test_sample(settings, logger)
    assert counts == {"final": 2, "vote_negative": 2, "lingua_reject": 1}
    sample = read_csv(root / "2_gold_test" / "sample.csv")
    keys = {row["key"] for row in sample}
    assert "c0" not in keys and "c6" not in keys and "c7" not in keys  # dev gold, LLM PII, regex PII excluded
    assert {row["stratum"]: row["population"] for row in sample} == {"final": "3", "vote_negative": "2", "lingua_reject": "2"}
    assert "stratum" not in read_csv(root / "2_gold_test" / "annotator_A.csv")[0]
    with pytest.raises(ValueError):
        make_test_sample(settings, logger)
    assert evaluate_test_gold(settings, {})["status"] == "pending"
    for name in ("annotator_A.csv", "annotator_B.csv"):
        rows = read_csv(root / "2_gold_test" / name)
        for row in rows:
            row["label"] = "1" if row["key"] in {"c1", "c2", "c3", "c4"} else "0"
        write_csv(root / "2_gold_test" / name, ["key", "text", "label"], rows)
    agree_folder(settings, logger, "2_gold_test")
    accepted = {voter: {f"c{i}": (1 if i < 4 else 0, 0) for i in range(8)} for voter in settings["voters"]}
    result = evaluate_test_gold(settings, accepted)
    assert result["status"] == "done" and result["annotator_cohen_kappa"] == 1.0
    assert result["metrics_weighted"]["Full pipeline (corpus membership)"]["precision"] == 100.0


def test_development_gold_recheck(settings):
    from filter.step2_gold import make_recheck, recheck_agree
    root = settings["paths"]["output"]
    texts = {"id-1": "Chị review áo chống nắng đi ạ", "id-2": "Mình dùng AI để học bài",
             "id-3": "Hôm nay trời đẹp quá đi chơi thôi", "id-4": "Nhạc này chill quá trời luôn"}
    write_csv(settings["paths"]["read_cache"] / "c.csv", ["id", "text"], [{"id": k, "text": v} for k, v in texts.items()])
    write_csv(root / "1_prefilter" / "prefilter.csv", ["key", "id"], [{"key": f"c{i}", "id": f"id-{i}"} for i in range(1, 5)])
    write_csv(root / "2_gold" / "gold.csv", ["key", "label"], [{"key": "c1", "label": "1"}, {"key": "c2", "label": "0"},
                                                               {"key": "c3", "label": "0"}, {"key": "c4", "label": "1"}])
    logger = logging.getLogger("test")
    assert make_recheck(settings, logger) == 2
    exported = read_csv(root / "2_gold" / "recheck" / "annotator_A.csv")
    assert {row["key"] for row in exported} == {"c1", "c2"} and all(row["label"] == "" for row in exported)
    with pytest.raises(ValueError):
        make_recheck(settings, logger)
    for name in ("annotator_A.csv", "annotator_B.csv"):
        rows = read_csv(root / "2_gold" / "recheck" / name)
        for row in rows:
            row["label"] = "0" if row["key"] == "c1" else "1"
        write_csv(root / "2_gold" / "recheck" / name, ["key", "text", "label"], rows)
    result = recheck_agree(settings, logger)
    assert result["merge"] == {"rechecked": 2, "changed": 2}
    gold = {row["key"]: row["label"] for row in read_csv(root / "2_gold" / "gold.csv")}
    assert gold == {"c1": "0", "c2": "1", "c3": "0", "c4": "1"}
    assert {row["key"]: row["label"] for row in read_csv(root / "2_gold" / "gold_v1.csv")}["c1"] == "1"
    recheck_agree(settings, logger)  # idempotent: merges from v1 again
    assert {row["key"]: row["label"] for row in read_csv(root / "2_gold" / "gold.csv")} == gold


# ---------- CMI / SPF ----------

def test_cmi_spf_formula():
    from corpus_metrics.code_mixing_metrics import cmi_spf
    assert cmi_spf([]) == (0.0, 0.0, 0)
    assert cmi_spf(["univ", "univ"]) == (0.0, 0.0, 0)
    assert cmi_spf(["vi", "vi", "vi"]) == (0.0, 0.0, 0)
    cmi, spf, sw = cmi_spf(["vi", "en", "univ", "vi", "en"])  # univ is ignored: vi en vi en
    assert (round(cmi, 6), round(spf, 6), sw) == (50.0, 1.0, 3)
    cmi, spf, sw = cmi_spf(["vi"] * 8 + ["en", "en"])  # n - u = 10, max = 8; 1 switch over 9 boundaries
    assert (round(cmi, 6), round(spf, 6), sw) == (20.0, round(1 / 9, 6), 1)


def _cmi_files(settings, texts: list[str]):
    data = settings["paths"]["output"]
    rows = [{"key": f"k{i}", "id": f"id{i}", "text": t} for i, t in enumerate(texts)]
    write_csv(data / "1_prefilter/candidates.csv", ["key", "text"], rows)
    write_csv(data / "2_gold/annotator_A.csv", ["key", "text", "label"], [])
    write_csv(data / "3_batches/manifest.csv", ["key"], rows)
    write_csv(data / "id_readed/ViGoMix.csv", ["id", "text"], rows)
    settings["code_mixing_metrics"]["sample_size"] = 2


TAGGER_TEXTS = [
    "Xin lỗi bạn, editor chèn nhầm thông số. Mình đã cho sửa đoạn đó rồi ạ, thấy ít người để ý",
    "Chị Chloe ở Hà Nội tập gym, k biết sao nữa, i love it. Thanks team nha, video này hay",
    "Hôm nay AI làm hết rồi, khen em quá trời luôn, chill phết",
]


@pytest.mark.parametrize("segmenter", [
    pytest.param("vncorenlp", marks=pytest.mark.vncorenlp),
    "underthesea",
])
def test_cmi_tagger_rules(settings, segmenter):
    from corpus_metrics.code_mixing_metrics import Context, tag_texts
    _cmi_files(settings, TAGGER_TEXTS)
    ctx = Context(settings, segmenter)
    tags = {w: t for tagged in tag_texts(TAGGER_TEXTS, ctx) for w, t in tagged}
    assert tags["Xin lỗi"] == "vi" and tags["thông số"] == "vi"          # word segmentation
    assert tags["editor"] == "en" and tags["gym"] == "en" and tags["love"] == "en"
    assert tags["it"] == "en" and tags["ít"] == "vi"                       # context rule vs diacritics
    assert tags["k"] == "vi" and tags["i"] == "en"                         # teencode single letters
    assert tags["Chloe"] == "univ" and tags["Hà Nội"] == "univ"            # named entities
    assert tags["Thanks"] == "en" and tags["video"] == "vi" and tags["AI"] == "en"
    assert tags["khen"] == "vi" and tags["nha"] == "vi"


def test_cmi_version_pin_is_enforced(settings):
    from corpus_metrics.code_mixing_metrics import check_versions
    cfg = deepcopy(settings["code_mixing_metrics"])
    assert check_versions(cfg)["wordfreq"] == cfg["pinned_packages"]["wordfreq"]
    cfg["pinned_packages"]["wordfreq"] = "0.0.1"
    with pytest.raises(RuntimeError, match="pinned"):
        check_versions(cfg)


@pytest.mark.vncorenlp
def test_cmi_compute_is_reproducible_and_validation(settings):
    from corpus_metrics.code_mixing_metrics import compute, make_sample, validate
    log = logging.getLogger("test")
    _cmi_files(settings, TAGGER_TEXTS)
    first = compute(settings, log)
    assert first["statistics"]["comments"] == 3 and first["provenance"]["models_sha256"]
    compute(settings, log, verify=True)                       # byte-identical rebuild
    make_sample(settings, log)
    make_sample(settings, log, verify=True)
    ann = settings["paths"]["output"] / settings["code_mixing_metrics"]["annotation_folder"]
    auto = read_csv(ann / "auto_tags.csv")
    for name, flip in (("annotator_A.csv", None), ("annotator_B.csv", 0)):
        rows = read_csv(ann / name)
        for i, (r, a) in enumerate(zip(rows, auto)):
            r["label"] = ("univ" if a["auto"] != "univ" else "vi") if i == flip else a["auto"]
        write_csv(ann / name, list(rows[0]), rows)
    assert validate(settings, log) == {}                      # one disagreement awaits adjudication
    adj = read_csv(ann / "disagreements.csv")
    assert len(adj) == 1
    adj[0]["final_label"] = adj[0]["label_A"]
    write_csv(ann / "disagreements.csv", list(adj[0]), adj)
    result = validate(settings, log)
    assert result["tagger_accuracy_percent"] == 100.0 and result["adjudicated"] == 1
    assert result["sample_cmi_human"] == result["sample_cmi_tagger"]
