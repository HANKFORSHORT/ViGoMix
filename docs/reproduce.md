# Reproduce the ViGoMix pipeline

Use a writable checkout on Linux. The paper environment used Python 3.14.10. The default CMI/SPF analysis also needs Git, mise, GNU sha256sum, and the Java version installed by the VnCoreNLP setup script. Java is needed only for the default CMI/SPF segmenter.

## Setup and smoke test

From the checkout root:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r scraper/requirements.txt -r filter/requirements.txt -r corpus_metrics/requirements.txt
cp scraper/config.example.yaml scraper/config.yaml
python -m pytest -m "not vncorenlp" filter/test_filter.py
```

Run the full suite with `python -m pytest filter/test_filter.py` after setting up VnCoreNLP. The tests use synthetic inputs and cover screening, gold sampling, export, majority voting, and reporting. They need no YouTube API key or web model sessions. Create the virtual environment again after moving a checkout; virtual environment entry points can embed the original path.

Module commands use the checkout root for default config and YAML paths. To run from anywhere, invoke the launcher with your active environment:

```bash
python "/path/to/vigomix_git/vigomix.py" scraper --help
python "/path/to/vigomix_git/vigomix.py" filter --help
```

Explicit CLI paths such as `--config`, `--input`, and `--file` resolve from the calling directory. Absolute paths work too. The filter keeps text-bearing output and cache paths under the checkout's `data/`. To separate reports for different runs, copy `filter/config.yaml` to a local config and set a different `paths.report`. Pass that config to every filter command in the run.

## Run the workflow

1. Configure sources in `scraper/config.yaml` or use the documented broad preset. Run `python -m scraper collect` or `python -m scraper collect-links`, followed by `python -m scraper merge` when you need to rebuild the dated ID snapshot. For an imported snapshot, start with the ID list and its text cache.
2. Set `YOUTUBE_API_KEY` privately if you need to fetch texts. Run `python -m scraper read` or let `filter prefilter` fetch missing comments. A complete reader cache allows prefiltering offline.
3. Run `python -m filter prefilter --input /path/to/snapshot.csv` to pin the input. Run `python -m filter gold`. Have both annotators label their files independently using [PIPELINE.md](../PIPELINE.md). Run `python -m filter agree`, adjudicate disagreements, and run it again to produce gold labels.
4. Run `python -m filter package` and give the resulting ZIP to each independent voter. Follow the prompt and put their CSVs in the configured voter folders under `data/filtered_data/4_votes/`. Run `python -m filter votes` to validate inputs, aggregate decisions, and write the corpus and report. The [filter guide](../filter/README.md) describes vote corrections, rechecks, and how to recover missing votes.
5. Run `python -m filter testgold` for a held-out evaluation. Complete blind annotation and adjudication with `python -m filter testagree`, then rerun `python -m filter votes` to write the held-out metrics.
6. For CMI/SPF, run `bash corpus_metrics/vncorenlp/setup.sh` and `python -m corpus_metrics cmi`. The setup pins the Java distribution and checks the VnCoreNLP files. Python locates that JDK via mise. You can set `VIGOMIX_JAVA` to a Java 21.0.13 executable from an existing JDK. Use `python -m corpus_metrics cmi --verify` to check the outputs of this checkout and `python -m corpus_metrics cmi --segmenter underthesea` for the robustness run. See the filter guide for token annotation and validation.

## Reproducing the paper results

The release separates runnable source and aggregate reports from local research inputs. For exact replay, obtain authorized access to the frozen ID snapshot and reader cache, the development and held-out annotation and adjudication files, the batch manifest and stored votes, and the audit records for vote adjustments. The original annotations and the adjusted votes document which decisions came from the models and which came from the research team. Keep these files in their documented paths under `data/`. Do not upload text-bearing exports or the private release bundle to the code repository.

Run `votes` against the archived intermediate files to recompute the final report without recollecting comments or relabeling them. A fresh collection can differ because comments can change or disappear. Fresh web model votes can differ too. Only aggregate human agreement and benchmark scores are included in this release. Fresh CMI/SPF provenance records the portable configuration in this checkout, so its configuration and Java wrapper hashes can differ even when the input, models, and computed metrics match.
