# Human annotations

Follow the [dataset download instructions](../README.md#download-the-dataset) to obtain `annotations/annotator_A.csv` and `annotations/annotator_B.csv`. The two CSVs contain only comment IDs and the label sets assigned by reviewers A and B before adjudication. Both could see model suggestions. Label order has no significance.

Run `python annotation/verify.py` from the repository root to compare both files with the official splits and check the adjudication counts. This requires only Python 3.10 or later. The script checks every nonempty intersection. A third reviewer supplied the final labels for disjoint cases. Their decisions are represented by the final corpus labels and cannot be inferred from A and B alone.

For new annotations, provide three CSVs with columns `id,labels`. The third file must cover exactly the IDs where the first two sets are disjoint. Run `python annotation/combine.py a.csv b.csv adjudications.csv final.csv`. The output path must be new.

The [human instructions](../docs/annotation_guidelines.md) describe the original annotation interface. Its text, notes and suggestions are absent from the released CSVs. The [emotion prompt](../prompts/emotion.md) provides the label definitions. The model stage counted each label separately and retained labels chosen by at least two of three models for the ensemble. The separate human review determined the final labels.
