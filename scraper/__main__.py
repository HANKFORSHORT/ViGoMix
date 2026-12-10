"""Run the collect, collect-links, merge, or read CLI commands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .common import DEFAULT_CONFIG, DEFAULT_LINKS, load_config, setup_logger


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect YouTube comment IDs and read their text locally")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("collect", "collect-links", "read", "merge"):
        command = commands.add_parser(name)
        if name != "merge":
            command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
        if name == "collect-links":
            command.add_argument("--file", type=Path, default=DEFAULT_LINKS, help="text file with one YouTube video URL per line")
    args = parser.parse_args()

    try:
        config = load_config(args.config) if args.command != "merge" else None
        logger = setup_logger()
        if args.command == "collect":
            from .collect import collect

            collect(config, logger)
        elif args.command == "collect-links":
            from .collect import collect_links

            collect_links(args.file, config, logger)
        elif args.command == "read":
            from .read import read_all

            read_all(config, logger)
        else:
            from .collect import merge_ids

            merge_ids(logger)
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        # API keys and comment text are never included in our exception messages.
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
