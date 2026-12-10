# Corpus metrics

This analysis reads the final corpus produced by `filter votes` and calculates the Code-Mixing Index (CMI) and Switching Point Fraction (SPF). CMI measures the balance of languages within a comment. SPF measures how often consecutive language-tagged tokens switch language. The analysis uses the filter's lexical policy and writes aggregate metrics and provenance, plus local per-comment scores.

Run from the checkout root after the filter has produced `data/filtered_data/id_readed/ViGoMix.csv`.

```bash
python -m pip install -r corpus_metrics/requirements.txt
bash corpus_metrics/vncorenlp/setup.sh
python -m corpus_metrics cmi
python -m corpus_metrics cmi --verify
python -m corpus_metrics cmi --segmenter underthesea
```

Use `cmisample` to export token annotation files and `cmivalidate` after annotation and adjudication. Settings are under `code_mixing_metrics` in [filter/config.yaml](../filter/config.yaml). See the [reproduction guide](../docs/reproduce.md) for prerequisites, working directories, and input artifacts.
