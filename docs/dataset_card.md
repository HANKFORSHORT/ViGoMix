# ViGoMix dataset card

ViGoMix supports multilabel emotion recognition and analysis of Vietnamese–English code-mixing. The source consists of public YouTube comments and replies collected from October through December 2026. Filtering retained 12,427 of 75,901 candidates. See the [selection method](../PIPELINE.md) and [filtering rules](filtering_guidelines.md).

## Records and splits

[Download the dataset from Hugging Face](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix) or follow the [CLI instructions](../README.md#download-the-dataset).

Each UTF-8 CSV has one record per comment. Preserve the ID as an opaque string, including any period in a reply ID. The three files are disjoint by comment ID. The development file corresponds to the validation role in the training code.

| File | Comments | Use |
| --- | ---: | --- |
| [train.csv](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix/blob/main/data/train.csv) | 9,877 | Fit the model |
| [dev.csv](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix/blob/main/data/dev.csv) | 1,273 | Select checkpoints |
| [test.csv](https://huggingface.co/datasets/HANKFORSHORT/ViGoMix/blob/main/data/test.csv) | 1,277 | Report held-out scores |

| Column | Meaning |
| --- | --- |
| id | YouTube comment ID, also the join key for human annotations |
| labels | Unordered set of English label names separated by semicolons. Neutral occurs alone. |
| cmi | Code-Mixing Index on a 0–50 scale for two languages |
| spf | Switch-point fraction on a 0–1 scale |

The original split used iterative stratification with seed 4031 over the 28 label indicators and four CMI bands, [0,10), [10,20), [20,30) and [30,50]. Use the published assignments. Thread and video overlap can occur across splits.

## Language measures

VnCoreNLP segments words. The tagger uses named entities, lexical rules and word frequencies. Remove language-independent tokens, then let n be the number of remaining words, v and e the Vietnamese and English counts, and s the number of adjacent language changes. CMI equals 100 × min(v,e) / n. SPF equals s / (n − 1). A measure is zero when its denominator is nonpositive. Scores are rounded to four decimal places. A selected comment can have zero detected English words because the automated tagger and selection rules can disagree.

## Emotion annotation

Two reviewers independently assigned any of 27 emotions or neutral, with model suggestions visible. We used their common labels for 11,716 comments. A third reviewer labelled 711 comments where the sets were disjoint. The corpus contains 22,750 label assignments and 6,673 multilabel comments. The [annotation guidelines](annotation_guidelines.md) explain the evidence required for each decision. The original workflow allowed an unknown flag for review. It is absent from the release.

A and B chose identical sets for 8,082 comments (65.04%). Mean Jaccard similarity was 0.804, Krippendorff’s alpha with Jaccard distance was 0.786 and macro Cohen’s kappa was 0.857. Shared suggestions can increase agreement. Individual reviewer labels are for agreement analysis. Do not use them as features when evaluating emotion recognition.

## Scope and privacy

Search-based sampling on one service and exclusion of comments of ten words or fewer limit generalization. The labels describe perceived expression in a comment and cannot establish the author's mental state. Rare labels have very few examples.

The release omits comment text and account details. IDs can still resolve to public comments and are not anonymous. Availability changes when comments are edited or deleted. Respect removal requests, platform terms and applicable permissions. Avoid attempts to identify individual reviewers or profile commenters. Do not redistribute retrieved text or include it in issues.

## Label vocabulary

amusement, excitement, joy, love, desire, optimism, caring, pride, admiration, gratitude, relief, approval, realization, surprise, curiosity, confusion, fear, nervousness, remorse, embarrassment, disappointment, sadness, grief, disgust, anger, annoyance, disapproval, neutral.
