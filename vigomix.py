"""Run the public ViGoMix commands from any directory."""

import argparse
import importlib
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=("scraper", "filter", "corpus_metrics"))
    args = parser.parse_args(sys.argv[1:2])
    sys.argv = [f"{sys.argv[0]} {args.component}", *sys.argv[2:]]
    return importlib.import_module(f"{args.component}.__main__").main()


if __name__ == "__main__":
    raise SystemExit(main())
