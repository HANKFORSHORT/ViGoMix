# ViGoMix

ViGoMix builds and evaluates a Vietnamese–English code-mixing corpus from YouTube comments. The scraper collects comment IDs and fetches text into a local cache. The filter screens comments, packages candidates for manual model annotation, aggregates votes, and measures corpus quality. The repository also includes the CMI/SPF analysis.

## Start here

1. Follow the [reproduction guide](docs/reproduce.md) to set up the environment and verify it on synthetic data.
2. Use the [scraper guide](scraper/README.md) and [filter guide](filter/README.md) for command options and the manual annotation steps.
3. See [PIPELINE.md](PIPELINE.md) for the methodology and labeling rules.

| Component | Entry point |
|---|---|
| Scraper | `python -m scraper --help` |
| Filter and gold evaluation | `python -m filter --help` |
| [Corpus metrics](corpus_metrics/README.md) | `python -m corpus_metrics --help` |

Run the module commands from the checkout root. From elsewhere, use `python /path/to/vigomix_repo/vigomix.py filter --help` or replace `filter` with `scraper`. See the [component conventions](docs/components.md) when extending the pipeline.

## Paper artifacts

The archived run used the 2026-12-08 snapshot of 70,879 IDs. The aggregate [filter report](results/filter/report.md) records 11,575 final comments and documents evaluation on the development and held-out sets. The [CMI/SPF report](results/filter/cmi_spf.json) records the analysis and input fingerprints. Running the pipeline writes new results under the paths in the filter configuration.

Collection and web model annotation can vary between runs. Matching the paper's counts requires the frozen inputs and annotations for that run. See the [data and replication notes](docs/reproduce.md#reproducing-the-paper-results).
