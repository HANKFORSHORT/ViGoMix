# YouTube comment IDs and local reader

This folder contains a small two-step research tool. The collector discovers
videos and writes comment **IDs only**. The reader uses the official YouTube
Data API to retrieve comment text by ID into local CSV files. Do not commit,
publish, or share the reader output. Author metadata is not saved as separate
fields; comments themselves may still mention people or contain links.

## Files

```text
scraper/
├── __init__.py       # Python package marker
├── __main__.py       # collect, collect-links, merge, read CLI
├── collect.py        # video discovery and ID-only CSVs
├── common.py         # paths, config validation, logging, CSV helpers
├── config.example.yaml  # safe starter configuration
├── config.yaml       # local sources and limits; Git-ignored
├── config_broad_vi.yaml  # optional Vietnamese-led keyword preset
├── link.txt          # your hand-picked video URLs or IDs, one per line
├── read.py           # API lookup by ID and local text CSVs
├── README.md         # detailed run guide
├── requirements.txt  # pinned dependencies
├── logs/             # local progress log, Git-ignored
└── old_collectors/   # legacy code, unchanged
```

## Setup

From the checkout root:

```bash
python -m pip install -r scraper/requirements.txt
cp scraper/config.example.yaml scraper/config.yaml
```

Edit `scraper/config.yaml`. Fill one or more of `keywords`, `channels`,
`playlists`, or `videos`. A channel can be a YouTube URL or `@handle`; an
unqualified channel is searched across its videos, Shorts, and streams tabs.
Playlists should be URLs. Keyword searches have no configured result cap unless
`search_results_per_keyword` is set, but YouTube may limit the results it returns.

For the reader, set `YOUTUBE_API_KEY` in your local environment using your own
YouTube Data API key. Do not put it in a tracked file or paste it into a shell
command that will be saved in history. For example, in Bash:

```bash
read -rs -p "YouTube API key: " YOUTUBE_API_KEY; echo
export YOUTUBE_API_KEY
```

The existing legacy key config remains a
local fallback if the environment variable is absent. `scraper/old_collectors/`,
`scraper/config.yaml`, and `scraper/link.txt` are Git-ignored. The reader never
prints the key or writes it to the log.

## Broad Vietnamese-led discovery preset

`config_broad_vi.yaml` contains 210 unique searches across 21 subjects,
including news, education, work, technology, entertainment, food, travel,
sports, health, family, and culture. Queries rotate through subjects, so
`max_videos: 100` samples varied topics before the next run. It asks for five
results per query and caps each video at 500 comments. Re-running skips
completed video CSVs and can collect more videos.

```bash
python -m scraper collect --config scraper/config_broad_vi.yaml
```

This preset biases discovery toward Vietnamese videos; the collector does not
check video or comment language. A later filter must identify Vietnamese and
Vietnamese–English code switching in the retrieved text. Edit or replace the
keywords for the population you want to sample. Search ranking and the
per-video comment cap affect coverage.

## Collect hand-picked videos from a text file

Edit `scraper/link.txt` and put one YouTube video URL or 11-character video ID
on each line. The file can contain one link or many. `watch`, `youtu.be`,
`shorts`, and `live` video URLs are supported. Blank lines and lines starting
with `#` are ignored. Duplicate video IDs are collected once; invalid lines
are reported with line numbers and skipped. Save the file as UTF-8 (a UTF-8 BOM
is accepted).

```text
https://www.youtube.com/watch?v=VIDEO_ID
https://youtu.be/VIDEO_ID
```

Replace `VIDEO_ID` with a real 11-character YouTube video ID, then run:

```bash
python -m scraper collect-links
# Or use another text file:
python -m scraper collect-links --file /path/to/links.txt
```

`collect-links` uses only the videos in that file. It takes pacing, retry,
reply, and limit settings from `scraper/config.yaml` by default; `--config`
selects a different settings file. It writes the same ID-only CSVs as `collect`
and skips completed videos on reruns. Its output can be read with the normal
`read` command. Create `scraper/link.txt` locally and add at least one real link before running it.

## Run

From the checkout root:

```bash
python -m scraper collect --config scraper/config.yaml
python -m scraper merge
python -m scraper read
```

`collect` finds videos with `yt-dlp`, downloads accessible comments with
`youtube-comment-downloader`, keeps only the IDs, and writes one completed
`data/raw_data/raw_id/prejunction/<video_id>.csv` with the single column
`id` per video. Replies are included by default. Completed CSVs are skipped
on reruns. A failed video leaves no completed CSV and can be retried. Set
`max_videos` and `max_comments_per_video` for a small run. A video that reaches
the comment limit is considered complete and skipped later.

After `collect` or `collect-links` finishes, the collector writes a merged
ID-only snapshot at `data/raw_data/raw_id/YYYY-MM-DD_preprocessing.csv`, using
the local Vietnam date. If interrupted normally, it also refreshes the
snapshot from completed source files. Run `scraper merge` to rebuild it after
a forced stop or manual source update. A rerun on the same date replaces that
date's snapshot; a new date creates a new snapshot. The format is ordinary
UTF-8 CSV. Because it has only one `id` column, each data line contains an ID
and no comma. The folder `raw_id/` contains
only these merged snapshots; `prejunction/` holds per-video CSVs and the legacy
`preprocessing.csv` with text, which stays local and Git-ignored.

`read` processes the per-video ID CSVs in `prejunction/` and writes matching files under
`data/raw_data/raw_id_readed/` with exactly `id,text` columns. The reader
appends only IDs absent from the output file. Deleted or otherwise unavailable
comments get an empty `text` field and their IDs are logged. CSVs use
`utf-8-sig` and standard CSV quoting, including for Vietnamese, commas, and
newlines. Console and `scraper/logs/scraper.log` messages contain IDs and counts,
never comment text.

Both `data/` and `scraper/logs/` are Git-ignored. The reader CSVs are a local
exception to the research workspace's usual temporary-text rule. Remove them
when they are no longer needed for annotation.

## Limits

YouTube can rate-limit or block requests from an IP. Discovery and the
unofficial comment downloader rely on YouTube page structures that can change;
they cannot guarantee every comment or every search result. An empty ID file
means no accessible comments were returned; it may also indicate disabled,
private, or deleted content. The reader's API has a daily quota. Its
`textDisplay` can differ from the author's original text, and a deleted ID
cannot be rehydrated. The reader stops on quota or authentication errors and
retains already completed rows for the next run.
