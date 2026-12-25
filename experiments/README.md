# Official emotion benchmark

[Download the official splits](../README.md#download-the-dataset) before training or scoring.

## Score existing predictions

Run `python experiments/evaluate.py path/to/pred_test.csv`. Scoring uses the public test file and the Python standard library. Each row must contain an ID and 28 probabilities. Use the header `id` followed by the ordered label names from [config.json](config.json). The evaluator rejects missing, extra or repeated IDs. Scores are percentages at a threshold of 0.5. Macro F1 averages all 28 labels with undefined scores set to zero. Weighted F1 weights each label by its gold support. Example F1 averages one F1 score per comment.

[Published scores](../results/benchmark_results.json) come from slides 14 and 16 of the ViGoMix presentation. Macro and weighted F1 cover the 1,277 held-out comments. The two example F1 columns and slopes cover all 12,427 comments. E→M trains on ViGoEmotions. M→M uses five-fold out-of-fold predictions on ViGoMix. The slope is the change in example F1 points per ten CMI points, adjusted for length and emotion labels. We selected the checkpoint with the highest development macro F1 over 12 epochs. See the configuration for pinned model revisions, optimizer parameters and batch sizes.

## Train with authorized inputs

Training requires a complete local CSV with id and text, independently obtained preprocessing assets from [ViGoEmotions](https://github.com/ricardo-tran/ViGoEmotions) and model access. Place patterns.json, teencode4.txt and emojis.json under private/assets. The preprocessing code credits the original notebooks. Respect their usage terms. Keep inputs and outputs under private/ and out of Git.

```bash
python -m pip install -r experiments/requirements.txt
python experiments/prepare.py private/texts.csv
python experiments/train.py --task test1 --model phobert --seed 1 --protocol test1 --preprocess scenario1 --vigomix private --vigoemotions private/assets --out private/phobert
python experiments/evaluate.py private/phobert/pred_test.csv
```

Use a separate output directory for each run. Training can be expensive. Add --smoke for a small pipeline check. Smoke predictions are incomplete and cannot be scored as an official run. Archived cross-validation assignments, external corpora, optional normalization assets, model weights and per-example predictions are outside this release. Use the test1 command above for the exported benchmark.
