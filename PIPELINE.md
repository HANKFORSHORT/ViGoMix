# ViGoMix comment selection and language tagging

This guide covers the filtering stage. For emotion annotation, final labels and the official split, see [the dataset card](docs/dataset_card.md).

ViGoMix is a dataset of primarily Vietnamese YouTube comments that contain English insertions. To select comments, we combine initial screening, independent assessment by three language models, and evaluation against a human-annotated gold set. We adapted the VietMix method for YouTube data.

```text
Select YouTube sources
        ↓
Collect and merge comment IDs
        ↓
Retrieve comment text
        ↓
Screen for quality and personal information
        ↓
Apply a high-recall language filter
        ├── Sample gold items from both accepted and rejected groups
        │       ↓
        │   Two annotators label independently → resolve disagreements → gold set
        │
        └── Combine candidates and gold items → three independent model assessments
                                                   ↓
          Apply lexical rules → validate votes → majority vote → exclude PII
                                                   ↓
                                      ViGoMix IDs and reports
```

## 1. Select sources and collect comments

We select YouTube videos using keywords, channels, playlists, or direct video links. We collect the IDs of accessible comments and replies, then merge the lists and remove duplicate IDs.

Vietnamese search terms steer collection toward Vietnamese content. The resulting videos and comments can still contain other languages. Coverage also depends on the selected sources and which comments are accessible at the time of collection.

## 2. Retrieve text and screen comments

We retrieve comment text by ID for analysis. Deleted or inaccessible comments are excluded from later stages.

We then exclude comments in this order: duplicate text, links, emoji or symbols only, insufficient length, and personally identifiable information (PII) detected by rules. The default length threshold excludes comments of **10 words or fewer**. Removing duplicate text limits the influence of copied comments on YouTube.

Examples of PII include email addresses, phone numbers, account or government ID numbers, usernames, and social media contact information. We exclude the entire comment when we detect PII, since rehydrating an ID retrieves the original text.

## 3. Filter by language

The language filter looks for evidence of Vietnamese and possible English. It prioritizes **high recall** by retaining some Vietnamese comments without diacritics for later model assessment, even when the evidence of English is unclear.

This step selects candidates for annotation. We also sample from the rejected group to estimate how much code-mixing the language filter misses.

## 4. Build the human-annotated gold set

We sample comments that passed initial screening, including comments that **passed** and **failed** the language filter. The default sample contains 400 comments, split evenly between the two groups when both have enough items.

Two annotators label independently using the rules below. The entire comment is the unit of analysis. Identify the primary language from the structure and message of its clauses, including Vietnamese written without diacritics. Assign 0 when the evidence is insufficient to identify Vietnamese as the primary language.

- **1 — Code-mixed.** The comment is primarily Vietnamese and includes a word, abbreviation, phrase, or clause clearly used as English. The comment “Mình xem đi xem lại vì this video made my day, nhất là đoạn cuối” includes an English clause and receives 1.
- **0 — No code-mixing.** The comment is entirely Vietnamese, including Vietnamese without diacritics, or primarily English or another language. A Vietnamese comment whose only possible English elements are names, brands, titles, or loanwords used in Vietnamese syntax also receives 0.
- **Loanwords.** In this project, “ok,” “oke,” “video,” “vid,” “tivi,” “tv,” “meme,” “review,” “vlog,” “game,” “clip,” “camera,” “MC,” “rap,” “rapper,” “hot,” and “top,” including plural forms, count as loanwords in Vietnamese sentences or standalone responses. “Video này ok, cái meme cuối làm mình cười quá” and “Chị review áo chống nắng đi ạ” both receive 0. The abbreviation “AI” for artificial intelligence counts as English, so “Mình dùng AI để học” receives 1. The Vietnamese word “ai” counts as Vietnamese even when the entire sentence is capitalized. Vietnamese chat abbreviations such as “ko,” “dc,” “bt,” “ng,” “vs” (meaning “với”), and “cx” provide no evidence of English. We finalized this list on 9 December 2026 using the human gold labels. If a loanword occurs inside an English phrase or clause inserted into a primarily Vietnamese comment, assign 1 based on the full phrase or clause. Assign 0 when the English insertion is unclear.
- **Song lyrics.** Assign 0 when a comment simply reproduces bilingual lyrics without expressing the commenter's own reaction, opinion, or message about the excerpt. A lyric excerpt can support a label of 1 when the commenter uses it in their own Vietnamese message to express a feeling, reaction, or opinion and the excerpt contains English used as English. A song title or a standalone lyric excerpt is insufficient on its own.

A single word or abbreviation counts only when its context clearly shows English use outside the conventional loanword cases. Names, brands, titles, URLs, and usernames alone are insufficient. A quoted English clause can count when it contributes to the message. For example, “Mình xem lại cả phim The Dark Knight tối qua” receives 0, while “Toi xem lai ba lan vi I missed the ending, gio moi hieu” receives 1.

Treat each full name as a single span, including names of people, brands, products, models, versions, and works. Use context to recognize the span even when capitalization is missing. Apply the ViGoMix lexical policy to technical and domain terms. Exclude listed loanwords when they function as ordinary Vietnamese. Outside names, count a term as English when the context clearly shows that it carries its English technical meaning, including in Vietnamese syntax, unless the policy explicitly exempts it. If the same word appears in both roles, count only the technical use outside the name.

For example, “Chiếc porsche 911 turbo s này đẹp quá” receives 0 because “turbo” is part of the model name. “Xe này có turbo” receives 1 because “turbo” describes a technical feature. Similarly, “Mình nghe lại bài Bad Habits tối qua” receives 0 because the English words form the song title, and “Mình giảm latency bằng cách đổi máy chủ” receives 1 because “latency” is used as a technical term.

This is the operational definition used in ViGoMix. Annotators assess loanwords in context, using the list to apply the project's agreed cases consistently. [Poplack, Distinguishing Borrowing and Code-Switching](https://academic.oup.com/book/3547/chapter-abstract/144808605)

After both annotators finish, we measure their agreement. We discuss disagreements using the rules above and adjudicate each one to produce the **gold set** used for evaluation.

## 5. Collect three independent model assessments

We combine candidate comments with the full gold sample and split them into batches for independent assessment. The three models are **GPT 6.2 Sol**, **Gemini Hydrogen**, and **Claude 5.5 Sonnet**, used via their web interfaces on **8 December 2026**. Including gold comments rejected by the language filter allows comparison across methods on the same sample. Models receive opaque comment keys.

Each model makes two independent decisions:

1. Does the comment contain Vietnamese–English code-mixing?
2. Does the comment contain information that identifies or enables contact with a private individual?

A public figure's name alone is insufficient for a PII flag. The instructions ask models to flag a comment when uncertain about information relating to a private individual.

## 6. Validate and aggregate votes

Two rules finalized after model annotation are applied to the stored answers before majority voting. This uses the existing model outputs.

- **Song lyrics.** For comments that solely reproduce bilingual lyrics, set the code-mixing label to 0 for all three models.
- **Loanwords and “AI.”** If every possible English word in a comment is covered by the loanword list in section 4, set all three code-mixing labels to 0. If a primarily Vietnamese comment uses “AI” as the English abbreviation, set all three to 1.

We log each adjustment with the prior label and report how many labels changed. Because the gold labels informed the loanword list, evaluation on that gold set may overestimate performance. A fresh gold set provides an independent check.

Validation finds missing answers, invalid keys or labels, and duplicate answers with conflicting labels. Missing votes are sent back for completion. The system leaves them unresolved until answers are available.

When all three votes are present, we label a comment code-mixed if **at least two models** assign 1. We record whether the decision is unanimous or based on a two-to-one split.

We assess PII separately. Under the current policy, **a single model PII flag** is enough to exclude a comment from the final corpus.

## 7. Produce the final corpus

A comment enters ViGoMix when it satisfies all four conditions:

1. It passes initial quality and PII screening.
2. It passes the language filter.
3. A majority of models label it code-mixed.
4. It passes the model PII policy.

Gold items rejected by the language filter remain available for evaluation and stay outside the final corpus, even if the models label them code-mixed. The corpus stores **comment IDs**. Comment text is used locally for analysis.

## 8. Evaluate and report

We compare predictions with the gold labels to calculate accuracy, precision, recall, and F1 for each model, the majority vote, and the full pipeline. The report includes counts at each stage, agreement statistics, PII exclusions, label adjustments made after model annotation, and F1 confidence intervals.

We call the original 400-comment gold set the **development set** because it informed the final annotation rules and loanword list. Results on this set may be optimistic. The development labels predate the lyric and loanword rules, so two annotators independently relabeled the 65 comments containing a listed loanword or “AI” using the frozen guideline. They worked without seeing the original labels or model votes. Selection was based on the presence of those terms. The original labels were retained for comparison.

For independent evaluation, we sampled a **new test set** of 600 comments outside the development set, stratified by pipeline outcome. It contains 300 comments from the final corpus to estimate corpus precision, 200 that passed the language filter but received a negative majority vote, and 100 that the language filter rejected. The latter two groups help estimate how much code-mixing the pipeline misses. Two annotators labeled independently under the frozen guideline without seeing model votes. We use inverse sampling probability weights to estimate performance in the evaluation population. The guideline remains fixed after the test set is drawn.

The original gold set samples equal numbers from the language filter's accepted and rejected groups. Its unweighted results reflect that sample. Consult the metrics for each group when interpreting those results.

### Measure code-mixing with CMI and SPF

We measure code-mixing in the final corpus using the Code-Mixing Index (CMI; Das & Gambäck, 2014) and Switching Point Fraction (SPF; Pratapa et al., 2018). Both are computed per comment and then averaged across comments.

- The unit is the **word**. VnCoreNLP uses RDRsegmenter to segment Vietnamese, so “xin lỗi” counts as one word. We use underthesea to check robustness and obtain similar results.
- Fixed rules assign each word `vi`, `en`, or `univ` using VnCoreNLP named-entity recognition, wordfreq frequencies, and the filter's lexical policy.
- The formulas exclude `univ` tokens, which include names, usernames, and strings outside the two target languages. Punctuation, numbers, and emoji are excluded before counting words.

The [corpus metrics component](corpus_metrics/README.md) provides the reproduction commands. Dependency versions are pinned and checked at runtime. After setup, computation uses local models and word lists. Parameters are stored in `filter/config.yaml`. Each run records SHA-256 hashes for the models, inputs, configuration, and output. Run `python -m corpus_metrics cmi --verify` to recompute the results and check for a byte-for-byte match.

We assess the tagger against a 100-comment sample that two annotators label independently at the word level. The validation report includes human agreement, tagger accuracy, and CMI/SPF calculated from both human and automatic tags.

## 9. Privacy limitations

Both the rules and the models can miss PII, and YouTube comments can change after collection. Before displaying text freshly retrieved by ID, screen that text for PII and hide comments that fail the check.
