# ViGoMix

ViGoMix contains **12,427 Vietnamese–English YouTube comments** represented by their IDs, final emotion labels and two measures of language mixing. The benchmark asks how well models recognize emotion as the balance and frequency of language switching change.

[Dataset on Hugging Face](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix) · [Dataset card](docs/dataset_card.md) · [Human annotation guidelines](docs/annotation_guidelines.md) · [Filtering guidelines](docs/filtering_guidelines.md) · [Evaluation](experiments/README.md)

## Download the dataset

[HANKFORSHORT/ViGoMix](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix) hosts the three official splits and the two human annotation files. This repository contains the code, prompts, guidelines and aggregate results. The dataset excludes comment text and individual model votes.

Run these commands from the repository root with Python 3.10 or later. If the dataset requires authentication, run `hf auth login` before downloading.

```bash
python -m pip install huggingface_hub
hf download HANKFORSHORT/ViGoMix --repo-type dataset --local-dir . \
  data/train.csv data/dev.csv data/test.csv \
  annotations/annotator_A.csv annotations/annotator_B.csv
python annotation/verify.py
```

The verifier checks that the splits are disjoint, both annotators cover the same IDs and shared labels match the final decisions. Git ignores the downloaded files.

| Official split | Local file | Comments |
| --- | --- | ---: |
| Train | `data/train.csv` | 9,877 |
| Development | `data/dev.csv` | 1,273 |
| Test | `data/test.csv` | 1,277 |

Join records by `id`. Split `labels` on semicolons and compare labels as sets. The split files also contain `cmi` (Code-Mixing Index) and `spf` (switch-point fraction). The [human annotation files](annotation/README.md) contain only IDs and reviewer labels.

To score your own predictions, run `python experiments/evaluate.py path/to/pred_test.csv`. See the [benchmark instructions](experiments/README.md) for the prediction format and training requirements.

## Results

The two reviewers chose identical label sets on 65.04% of comments. Their mean Jaccard similarity was 0.804. See [aggregate agreement](results/agreement.json) and [benchmark results](results/benchmark_results.json).

| Model | Macro F1 (%) | Weighted F1 (%) | Example F1 E→M (%) | Example F1 M→M (%) |
| --- | ---: | ---: | ---: | ---: |
| PhoBERT | 48.79 | 59.87 | 44.51 | 62.38 |
| viBERT | 39.85 | 49.80 | 37.02 | 52.00 |
| BARTpho | 42.83 | 53.22 | 35.53 | 51.48 |
| ViT5 | 46.13 | 57.40 | 42.63 | 58.13 |
| BamiBERT | 47.13 | 57.68 | 43.78 | 59.60 |
| ViSoBERT | 52.47 | 62.12 | 44.39 | 61.41 |
| mBERT | 41.67 | 51.88 | 37.20 | 53.02 |
| XLM-R | 46.32 | 57.34 | 43.49 | 59.06 |
| mmBERT | 52.63 | 62.82 | 44.24 | 62.31 |

The benchmark table comes from presentation pages 14 and 16. Macro and weighted F1 use the official test split. Example F1 covers all comments, using ViGoEmotions training (E→M) or five-fold cross-validation on ViGoMix (M→M).

## Construction and access

See the [selection pipeline](PIPELINE.md), [code setup](docs/reproduce.md), [filtering prompt](prompts/filtering.md), [emotion prompt](prompts/emotion.md), [language metrics](corpus_metrics/) and [human label aggregation](annotation/README.md).

The files omit original comment text, individual model votes, model replies, annotation notes, rejected examples and private evaluation inputs. Reproducing the original selection requires private inputs. IDs can identify public comments. Check permissions before retrieving or redistributing any material.

See [CITATION.cff](CITATION.cff) for attribution and [LICENSE](LICENSE) for the code terms. The [Hugging Face dataset card](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix) describes the scope of CC BY 4.0 for the dataset.
