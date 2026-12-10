"""Read comment text by ID through the official YouTube Data API."""

from __future__ import annotations

import csv
import os
import time
from pathlib import Path

import requests
import yaml

from .common import OLD_KEY_CONFIG, RAW_IDS, READ_IDS, VIDEO_ID, read_csv_ids


API_URL = "https://www.googleapis.com/youtube/v3/comments"


class ApiError(RuntimeError):
    def __init__(self, status: int, reason: str):
        self.status = status
        self.reason = reason
        super().__init__(f"YouTube API returned HTTP {status} ({reason})")


def _load_key() -> str:
    # A clone can provide its key without creating or committing a config file.
    env_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        config = yaml.safe_load(OLD_KEY_CONFIG.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError("Set YOUTUBE_API_KEY or provide the local legacy API key config") from exc
    key = config.get("api_key") if isinstance(config, dict) else None
    if not isinstance(key, str) or not key.strip() or key.lower() in {"your_api_key_here", "api_key_here"}:
        raise ValueError("No usable API key in the existing API key config")
    return key.strip()


def _api_request(ids: list[str], key: str, config: dict, session: requests.Session) -> dict:
    params = {"part": "snippet", "id": ",".join(ids), "textFormat": "plainText", "key": key}
    for attempt in range(config["retries"]):
        try:
            response = session.get(API_URL, params=params, timeout=30)
        except requests.RequestException:
            status, reason, data = 0, "networkError", None
        else:
            status = response.status_code
            time.sleep(config["delay_seconds"])
            if status == 200:
                try:
                    data = response.json()
                except ValueError:
                    status, reason, data = 0, "invalidJson", None
                else:
                    if isinstance(data, dict):
                        return data
                    status, reason, data = 0, "invalidResponse", None
            else:
                try:
                    payload = response.json()
                    reason = payload["error"]["errors"][0]["reason"]
                    if not isinstance(reason, str):
                        reason = "unknown"
                except (ValueError, KeyError, IndexError, TypeError):
                    reason = "unknown"
                data = None

        retryable = status == 0 or status == 429 or status >= 500 or reason in {"rateLimitExceeded", "userRateLimitExceeded"}
        if not retryable or attempt + 1 >= config["retries"]:
            raise ApiError(status, reason)
        time.sleep(config["backoff_seconds"] * 2**attempt)
    raise AssertionError("unreachable")


def _fetch_texts(ids: list[str], key: str, config: dict, session: requests.Session) -> dict[str, str | None]:
    try:
        response = _api_request(ids, key, config, session)
    except ApiError as exc:
        if exc.status == 404 and len(ids) > 1:
            midpoint = len(ids) // 2
            return _fetch_texts(ids[:midpoint], key, config, session) | _fetch_texts(ids[midpoint:], key, config, session)
        if exc.status == 404 and len(ids) == 1:
            return {ids[0]: None}
        raise

    found: dict[str, str | None] = {}
    for item in response.get("items", []):
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            snippet = item.get("snippet") or {}
            text = snippet.get("textDisplay")
            if isinstance(text, str):
                found[item["id"]] = text
    return {comment_id: found.get(comment_id) for comment_id in ids}


def _read_video(source: Path, key: str, config: dict, session: requests.Session, logger) -> tuple[int, int]:
    output = READ_IDS / source.name
    input_ids = read_csv_ids(source, ["id"])
    existing = set(read_csv_ids(output, ["id", "text"])) if output.exists() and output.stat().st_size else set()
    pending = list(dict.fromkeys(comment_id for comment_id in input_ids if comment_id not in existing))
    if not pending:
        if not output.exists() or output.stat().st_size == 0:
            with output.open("w", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream).writerow(["id", "text"])
        logger.info("Skipping read video %s: all IDs already processed", source.stem)
        return 0, 0

    is_new = not output.exists() or output.stat().st_size == 0
    read_count = missing_count = 0
    with output.open("a", encoding="utf-8-sig" if is_new else "utf-8", newline="") as stream:
        writer = csv.writer(stream)
        if is_new:
            writer.writerow(["id", "text"])
        size = config["api_batch_size"]
        for start in range(0, len(pending), size):
            batch = pending[start:start + size]
            texts = _fetch_texts(batch, key, config, session)
            for comment_id in batch:
                value = texts[comment_id]
                if value is None:
                    missing_count += 1
                    logger.warning("Comment %s is no longer available", comment_id)
                else:
                    read_count += 1
                writer.writerow([comment_id, value if value is not None else ""])
            stream.flush()
            os.fsync(stream.fileno())
    logger.info("Read %s: %d texts, %d unavailable", source.stem, read_count, missing_count)
    return read_count, missing_count


def read_all(config: dict, logger) -> None:
    READ_IDS.mkdir(parents=True, exist_ok=True)
    sources = sorted(path for path in RAW_IDS.glob("*.csv") if VIDEO_ID.fullmatch(path.stem))
    if not sources:
        logger.info("No collected ID files found")
        return
    key = _load_key()
    read_count = missing_count = 0
    with requests.Session() as session:
        for source in sources:
            read_new, missing_new = _read_video(source, key, config, session, logger)
            read_count += read_new
            missing_count += missing_new
    logger.info("Done: %d texts read, %d unavailable", read_count, missing_count)
