"""Discover videos and save one completed, ID-only CSV per video."""

from __future__ import annotations

import csv
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Iterator

from youtube_comment_downloader import YoutubeCommentDownloader
from yt_dlp import YoutubeDL

from .common import MERGED_IDS, RAW_IDS, video_id_from


class _QuietYtDlpLogger:
    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass


def _channel_sources(channel: str) -> list[str]:
    if channel.startswith("@"):
        channel = f"https://www.youtube.com/{channel}"
    channel = channel.rstrip("/")
    if channel.endswith(("/videos", "/shorts", "/streams")):
        return [channel]
    return [f"{channel}/{tab}" for tab in ("videos", "shorts", "streams")]


def _sources(config: dict) -> list[str]:
    sources = []
    for keyword in config["keywords"]:
        count = config.get("search_results_per_keyword")
        sources.append(f"ytsearch{count if count is not None else 'all'}:{keyword}")
    for channel in config["channels"]:
        sources.extend(_channel_sources(channel))
    sources.extend(config["playlists"])
    return sources


def _walk_entries(info: dict | None) -> Iterator[dict]:
    if not info:
        return
    entries = info.get("entries")
    if entries is None:
        yield info
        return
    for entry in entries:
        yield from _walk_entries(entry)


def discover_videos(config: dict, logger) -> Iterator[str]:
    seen: set[str] = set()
    for value in config["videos"]:
        video_id = video_id_from(value)
        if video_id is None:
            logger.warning("Skipping invalid video reference in config")
        elif video_id not in seen:
            seen.add(video_id)
            yield video_id

    for source_number, source in enumerate(_sources(config), start=1):
        for attempt in range(config["retries"]):
            try:
                options = {
                    "skip_download": True,
                    "extract_flat": "in_playlist",
                    "ignoreerrors": True,
                    "quiet": True,
                    "no_warnings": True,
                    "logger": _QuietYtDlpLogger(),
                    "cachedir": False,
                }
                with YoutubeDL(options) as ydl:
                    # Keep large searches, channels, and playlists lazy.
                    info = ydl.extract_info(source, download=False, process=False)
                    if info is None:
                        raise RuntimeError("Discovery returned no result")
                    for entry in _walk_entries(info):
                        video_id = next(
                            (found for value in (entry.get("id"), entry.get("url"), entry.get("webpage_url"))
                             if value and (found := video_id_from(str(value)))),
                            None,
                        )
                        if video_id and video_id not in seen:
                            seen.add(video_id)
                            yield video_id
                break
            except Exception as exc:
                logger.warning("Discovery source %d attempt %d failed: %s", source_number, attempt + 1, type(exc).__name__)
                if attempt + 1 < config["retries"]:
                    time.sleep(config["backoff_seconds"] * 2**attempt)
        time.sleep(config["delay_seconds"])


def _collect_one(video_id: str, config: dict, logger) -> int:
    output = RAW_IDS / f"{video_id}.csv"
    for attempt in range(config["retries"]):
        temporary: Path | None = None
        try:
            seen: set[str] = set()
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=RAW_IDS,
                prefix=f".{video_id}.", suffix=".tmp", delete=False,
            ) as stream:
                temporary = Path(stream.name)
                writer = csv.writer(stream)
                writer.writerow(["id"])
                downloader = YoutubeCommentDownloader()
                for comment in downloader.get_comments(video_id, sleep=config["delay_seconds"]):
                    if not config["include_replies"] and comment.get("reply", False):
                        continue
                    comment_id = comment.get("cid")
                    if not isinstance(comment_id, str) or not comment_id or comment_id in seen:
                        continue
                    writer.writerow([comment_id])
                    seen.add(comment_id)
                    limit = config.get("max_comments_per_video")
                    if limit is not None and len(seen) >= limit:
                        break
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, output)
            logger.info("Collected %s: %d IDs", video_id, len(seen))
            if not seen:
                logger.info("%s has no accessible comments (possibly disabled, private, deleted, or empty)", video_id)
            return len(seen)
        except Exception as exc:
            logger.warning("Video %s attempt %d failed: %s", video_id, attempt + 1, type(exc).__name__)
            if attempt + 1 < config["retries"]:
                time.sleep(config["backoff_seconds"] * 2**attempt)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    logger.error("Video %s could not be collected after %d attempts", video_id, config["retries"])
    return 0



def merge_ids(logger, date: str | None = None) -> Path:
    """Write an ID-only, dated snapshot from every source CSV in prejunction."""
    sources = sorted(RAW_IDS.glob("*.csv"))
    if not sources:
        raise ValueError(f"No source CSVs found in {RAW_IDS}")
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in sources}
    ids: set[str] = set()
    rows = 0
    for source in sources:
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or "id" not in reader.fieldnames:
                raise ValueError(f"Source CSV has no id column: {source.name}")
            for row in reader:
                comment_id = (row.get("id") or "").strip()
                if comment_id:
                    ids.add(comment_id)
                    rows += 1
    if sorted(RAW_IDS.glob("*.csv")) != sources or any(
        (path.stat().st_size, path.stat().st_mtime_ns) != state for path, state in before.items()
    ):
        raise RuntimeError("Source CSVs changed during merge; retry after collection settles")

    stamp = date or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        raise ValueError("Snapshot date must use YYYY-MM-DD")
    MERGED_IDS.mkdir(parents=True, exist_ok=True)
    output = MERGED_IDS / f"{stamp}_preprocessing.csv"
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8-sig", newline="", dir=MERGED_IDS,
            prefix=f".{stamp}_preprocessing.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow(["id"])
            writer.writerows((comment_id,) for comment_id in sorted(ids))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    logger.info("Merged %d source CSVs: %d rows, %d unique IDs into %s", len(sources), rows, len(ids), output.name)
    return output


def collect(config: dict, logger) -> None:
    RAW_IDS.mkdir(parents=True, exist_ok=True)
    # A killed process can leave a temporary ID file; it is never a completed video.
    for temporary in RAW_IDS.glob(".*.tmp"):
        if re.fullmatch(r"\.[A-Za-z0-9_-]{11}\..+\.tmp", temporary.name):
            temporary.unlink()
    if not any(config[name] for name in ("keywords", "channels", "playlists", "videos")):
        raise ValueError("Add at least one keyword, channel, playlist, or video to the config")

    processed = skipped = total_ids = 0
    try:
        for video_id in discover_videos(config, logger):
            if (RAW_IDS / f"{video_id}.csv").exists():
                skipped += 1
                logger.info("Skipping completed video %s", video_id)
                continue
            if config.get("max_videos") is not None and processed >= config["max_videos"]:
                break
            total_ids += _collect_one(video_id, config, logger)
            processed += 1
            time.sleep(config["delay_seconds"])
    finally:
        if any(RAW_IDS.glob("*.csv")):
            merge_ids(logger)
    logger.info("Done: %d videos attempted, %d skipped, %d IDs collected", processed, skipped, total_ids)


def collect_links(path: Path, config: dict, logger) -> None:
    """Collect IDs from one YouTube video link or ID per line in a UTF-8 file."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeError as exc:
        raise ValueError(f"Link file must be UTF-8: {path}") from exc

    video_ids: list[str] = []
    seen: set[str] = set()
    for line_number, line in enumerate(lines, start=1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        video_id = video_id_from(value)
        if video_id is None:
            logger.warning("Ignoring line %d in %s: expected a YouTube video URL or ID", line_number, path.name)
        elif video_id not in seen:
            seen.add(video_id)
            video_ids.append(video_id)

    if not video_ids:
        raise ValueError(f"No valid YouTube video links found in {path}")

    # The link file is the entire source list; config supplies only pacing and limits.
    link_config = {**config, "keywords": [], "channels": [], "playlists": [], "videos": video_ids}
    logger.info("Loaded %d unique video IDs from %s", len(video_ids), path.name)
    collect(link_config, logger)
