"""Run the four numbered, manual-vote code-mixing filter stages."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "filter" / "config.yaml"


def load_settings(path: Path) -> dict:
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or not isinstance(settings.get("paths"), dict):
        raise ValueError("Filter config must contain a paths mapping")
    for name in ("input", "read_cache", "output", "report", "scraper_config", "prompt", "log"):
        value = settings["paths"].get(name)
        if not isinstance(value, str) or not value:
            raise ValueError(f"Missing path setting: {name}")
        settings["paths"][name] = (ROOT / value).resolve()
    voters = settings.get("voters")
    if not isinstance(voters, list) or len(voters) < 3 or len(voters) % 2 != 1 or len(set(voters)) != len(voters) or not all(isinstance(v, str) and v.isidentifier() for v in voters):
        raise ValueError("voters must be a unique, odd-length list of at least three names")
    models = settings.get("voter_models", {})
    if not isinstance(models, dict) or any(key not in voters or not isinstance(value, str) or not value.strip() for key, value in models.items()):
        raise ValueError("voter_models must map voter aliases to nonempty model names")
    if not isinstance(settings.get("run_name"), str) or not settings["run_name"].replace("-", "_").isidentifier():
        raise ValueError("run_name must contain only letters, digits, underscores, or hyphens")
    if settings["paths"]["output"].is_relative_to(ROOT / "data") is False or settings["paths"]["read_cache"].is_relative_to(ROOT / "data") is False:
        raise ValueError("Text-bearing output and reader cache paths must stay under the checkout’s data/ directory")
    if settings.get("pii_vote_rule") not in {"any", "majority"}:
        raise ValueError("pii_vote_rule must be any or majority")
    if not isinstance(settings.get("min_words"), int) or isinstance(settings["min_words"], bool) or settings["min_words"] < 0:
        raise ValueError("min_words must be a nonnegative integer")
    if not isinstance(settings.get("deduplicate_text"), bool):
        raise ValueError("deduplicate_text must be true or false")
    if not isinstance(settings.get("pii"), dict) or not isinstance(settings.get("lingua"), dict):
        raise ValueError("pii and lingua must be mappings")
    for name in ("vi_min_conf", "en_token_conf"):
        value = settings["lingua"].get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise ValueError(f"lingua.{name} must be between 0 and 1")
    min_tokens = settings["lingua"].get("min_en_tokens")
    if isinstance(min_tokens, bool) or not isinstance(min_tokens, int) or min_tokens < 1:
        raise ValueError("lingua.min_en_tokens must be a positive integer")
    if not isinstance(settings["lingua"].get("allow_undiacritized_without_en"), bool):
        raise ValueError("lingua.allow_undiacritized_without_en must be true or false")
    min_digits = settings["pii"].get("min_digits")
    if isinstance(min_digits, bool) or not isinstance(min_digits, int) or min_digits < 1:
        raise ValueError("pii.min_digits must be a positive integer")
    for name in ("enabled", "email", "phone", "number", "handle", "social"):
        if not isinstance(settings["pii"].get(name), bool):
            raise ValueError(f"pii.{name} must be true or false")
    for name in ("number_markers", "social_markers"):
        value = settings["pii"].get(name)
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            raise ValueError(f"pii.{name} must be a list of nonempty strings")
    for name in ("seed", "bootstrap_seed"):
        if isinstance(settings.get(name), bool) or not isinstance(settings.get(name), int):
            raise ValueError(f"{name} must be an integer")
    for name in ("gold_size", "batch_size", "bootstrap_samples"):
        if not isinstance(settings.get(name), int) or isinstance(settings[name], bool) or settings[name] < 1:
            raise ValueError(f"{name} must be a positive integer")
    ratio = settings.get("gold_reject_ratio")
    if not isinstance(ratio, (int, float)) or not 0 <= ratio <= 1:
        raise ValueError("gold_reject_ratio must be between 0 and 1")
    return settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Filter YouTube comments with manual three-LLM voting")
    commands = parser.add_subparsers(dest="step", required=True)
    for name in ("prefilter", "gold", "agree", "export", "package", "lexical", "votes", "testgold", "testagree", "recheck", "recheckagree", "cmi", "cmisample", "cmivalidate"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
        if name == "prefilter":
            command.add_argument("--input", type=Path)
        if name == "export":
            command.add_argument("--missing", type=str)
        if name == "votes":
            command.add_argument("--allow-partial", action="store_true")
        if name == "lexical":
            command.add_argument("--dry-run", action="store_true")
        if name in ("cmi", "cmisample"):
            command.add_argument("--verify", action="store_true", help="rebuild and compare with the saved files")
        if name == "cmi":
            command.add_argument("--segmenter", choices=["vncorenlp", "underthesea"],
                                 help="default: code_mixing_metrics.segmenter; the other one is the robustness check")
    args = parser.parse_args()
    try:
        settings = load_settings(args.config)
        log_file = settings["paths"]["log"]
        if not log_file.is_relative_to(ROOT / "scraper" / "logs"):
            raise ValueError("Filter log must stay under scraper/logs")
        log_file.parent.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("filter")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        for handler in (logging.StreamHandler(), logging.FileHandler(log_file, encoding="utf-8")):
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        if args.step == "prefilter":
            from .step1_prefilter import run
            run(settings, args.input, logger)
        elif args.step == "gold":
            from .step2_gold import make_gold_sample
            make_gold_sample(settings, logger)
        elif args.step == "agree":
            from .step2_gold import agree
            agree(settings, logger)
        elif args.step == "export":
            from .step3_export import export
            export(settings, logger, args.missing)
        elif args.step == "package":
            from .step3_export import package
            package(settings, logger)
        elif args.step == "recheck":
            from .step2_gold import make_recheck
            make_recheck(settings, logger)
        elif args.step == "recheckagree":
            from .step2_gold import recheck_agree
            recheck_agree(settings, logger)
        elif args.step == "testgold":
            from .test_gold import make_test_sample
            make_test_sample(settings, logger)
        elif args.step == "testagree":
            from .step2_gold import agree
            agree(settings, logger, settings["test_gold"]["folder"])
        elif args.step == "cmi":
            from corpus_metrics.code_mixing_metrics import compute
            compute(settings, logger, args.verify, args.segmenter)
        elif args.step == "cmisample":
            from corpus_metrics.code_mixing_metrics import make_sample
            make_sample(settings, logger, args.verify)
        elif args.step == "cmivalidate":
            from corpus_metrics.code_mixing_metrics import validate
            validate(settings, logger)
        elif args.step == "lexical":
            from .lexical_policy import run
            run(settings, logger, args.dry_run)
        else:
            from .step4_votes import votes
            votes(settings, logger, args.allow_partial)
        return 0
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
