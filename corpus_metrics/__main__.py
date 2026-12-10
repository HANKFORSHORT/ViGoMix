"""Compute and validate ViGoMix CMI and SPF."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from filter.__main__ import DEFAULT_CONFIG, load_settings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="step", required=True)
    for name in ("cmi", "cmisample", "cmivalidate"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
        if name != "cmivalidate":
            command.add_argument("--verify", action="store_true")
        if name == "cmi":
            command.add_argument("--segmenter", choices=("vncorenlp", "underthesea"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logger = logging.getLogger("corpus_metrics")
    try:
        from .code_mixing_metrics import compute, make_sample, validate

        settings = load_settings(args.config)
        if args.step == "cmi":
            compute(settings, logger, args.verify, args.segmenter)
        elif args.step == "cmisample":
            make_sample(settings, logger, args.verify)
        else:
            validate(settings, logger)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
