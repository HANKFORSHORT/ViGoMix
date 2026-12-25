"""Shared paths, configuration, logging, and small CSV helpers."""

from __future__ import annotations

import csv
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml


ROOT = Path(__file__).resolve().parent.parent
SCRAPER_DIR = ROOT / "scraper"
MERGED_IDS = ROOT / "data" / "raw_data" / "raw_id"
RAW_IDS = MERGED_IDS / "prejunction"
READ_IDS = ROOT / "data" / "raw_data" / "raw_id_readed"
DEFAULT_CONFIG = SCRAPER_DIR / "config.yaml"
DEFAULT_LINKS = SCRAPER_DIR / "link.txt"
OLD_KEY_CONFIG = SCRAPER_DIR / "old_collectors" / "collector" / "test" / "config.yaml"
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def load_config(path: Path) -> dict:
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise ValueError(f"Config file not found: {path}") from exc
    if not isinstance(config, dict):
        raise ValueError("Config must be a YAML mapping")

    for name in ("keywords", "channels", "playlists", "videos"):
        value = config.get(name, [])
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            raise ValueError(f"{name} must be a list of nonempty strings")
        config[name] = [item.strip() for item in value]

    for name in ("max_videos", "max_comments_per_video", "search_results_per_keyword"):
        value = config.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError(f"{name} must be null or a positive integer")

    for name, default in (("retries", 3), ("api_batch_size", 50)):
        value = config.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
        config[name] = value
    if config["api_batch_size"] > 50:
        raise ValueError("api_batch_size must be at most 50")

    for name, default in (("delay_seconds", 1.0), ("backoff_seconds", 2.0)):
        value = config.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError(f"{name} must be a nonnegative number")
        config[name] = float(value)

    value = config.get("include_replies", True)
    if not isinstance(value, bool):
        raise ValueError("include_replies must be true or false")
    config["include_replies"] = value
    return config


def setup_logger() -> logging.Logger:
    log_dir = SCRAPER_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("scraper")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for handler in (logging.StreamHandler(), logging.FileHandler(log_dir / "scraper.log", encoding="utf-8")):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def video_id_from(value: str) -> str | None:
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        return value
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = ""
    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2 and parts[0] in {"shorts", "live", "embed", "v"}:
                candidate = parts[1]
    return candidate if VIDEO_ID.fullmatch(candidate) else None


def read_csv_ids(path: Path, expected_header: list[str]) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != expected_header:
            raise ValueError(f"Invalid CSV header in {path.name}; expected {','.join(expected_header)}")
        return [row["id"] for row in reader if row.get("id")]
