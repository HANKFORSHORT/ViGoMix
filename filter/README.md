# ViGoMix code-mixing filter: run guide and decisions

This implementation follows the heuristic → lingua → three-LLM validation pattern in [VietMix §3.2 and Appendix A.4](https://aclanthology.org/2026.eacl-long.342/). It adapts the method to YouTube comment IDs and manual AI chats. It stops at the ensemble vote, final ID list, and metrics report. It does not label emotion or train a sentiment model.

## Layout and data flow

```text
dated merged ID snapshot → existing scraper reader/cache → 1_prefilter → 2_gold
                                                 ↘ 3_batches → 4_votes
                                                               ↓
                                             id/ + id_readed/ + report
```

```text
filter/
├── __main__.py
├── config.yaml
├── prompt.md
├── step1_prefilter.py
├── step2_gold.py
├── step3_export.py
├── step4_votes.py
├── lexical_policy.py
├── test_gold.py
├── test_filter.py
├── requirements.txt
└── README.md

data/filtered_data/
├── 1_prefilter/      prefilter.csv, candidates.csv
├── 2_gold/           annotator_A.csv, annotator_B.csv, sample.csv,
│                   disagreements.csv, gold.csv, errors.csv
│                   recheck/ (blind v2 re-label), gold_v1.csv
├── 2_gold_test/      annotator_A.csv, annotator_B.csv, sample.csv,
│                   disagreements.csv, gold.csv  (held-out test set)
├── 3_batches/        batch_001.md, ..., manifest.csv
├── 4_votes/          gpt_6_2_sol/, claude_5_5_sonnet/, gemini_hydrogen/, validation.csv,
│                   votes_merged.csv, pii_dropped.csv, before_lexical_policy/,
│                   lexical_policy_adjustments.csv, lyrics_policy_adjustments.csv
├── id/               <run_name>.csv, id only
└── id_readed/        <run_name>.csv, id,text; local only

results/filter/       report.md, report.json; aggregate numbers only
scraper/logs/         filter.log; file names, keys, and counts only
```

The filter reads the scraper's cached `id,text` CSVs. Missing IDs are fetched through the **existing** `scraper.read._fetch_texts` function and cached in `data/raw_data/raw_id_readed/filter_rehydrated.csv`. The filter has no separate YouTube API client or key. The reader uses the local `YOUTUBE_API_KEY` environment variable, with the existing legacy config as a local fallback. Raw text remains under Git-ignored `data/`; final published data should use only `id/`.

## Setup

From the checkout root:

```bash
python -m pip install -r scraper/requirements.txt
cp scraper/config.example.yaml scraper/config.yaml
python -m pip install -r filter/requirements.txt -r corpus_metrics/requirements.txt
python -m pytest -m "not vncorenlp" filter/test_filter.py
```

All filter settings are in `filter/config.yaml`: input/cache/output/report paths, word threshold, duplicate switch, PII rules, lingua thresholds, gold size/ratio/seed, batch size, voters, PII vote policy, bootstrap settings, and run name. No secret is stored there. The default input is the latest dated `data/raw_data/raw_id/YYYY-MM-DD_preprocessing.csv` snapshot. `prefilter --input path.csv` selects a specific ID file. An input directory containing dated snapshots selects the latest by filename; another directory of `.csv` files reads all of them.

## Voter aliases and models

The folder names are used by the CLI, validation, merged CSV and
report. The three voter models are **fixed** for the ViGoMix run. All were used through their web interfaces on **2026-12-08**, and they are recorded in `config.yaml` under `voter_models`:

| Folder / CLI alias | Model | Interface | Date used |
|---|---|---|---|
| `gpt_6_2_sol` | GPT 6.2 Sol | web | 2026-12-08 |
| `gemini_hydrogen` | Gemini Hydrogen | web | 2026-12-08 |
| `claude_5_5_sonnet` | Claude 5.5 Sonnet | web | 2026-12-08 |

The previous folders `gpt`, `claude`, and `gemini` were renamed to the corresponding model names above. Do not mix answers from different models in the same voter folder.
Model attribution is based on the researcher’s verification, including
`gpt_6_2_sol` batches 001–002. The package ZIP and reports must be regenerated
to include updated model metadata.

## Full manual loop

1. Apply heuristics and lingua. The output has stable opaque keys derived from IDs; the keys do not change when new IDs are added. `prefilter.csv` records the first failing reason; `candidates.csv` contains original text only for comments that passed both stages.

   ```bash
   python -m filter prefilter
   # Or a chosen CSV or directory:
   python -m filter prefilter --input /path/to/ids.csv
   ```

2. Generate the in-domain gold sample. Both annotators independently fill `label` with `1` or `0` in `2_gold/annotator_A.csv` and `annotator_B.csv`; do not edit `key` or `text`.

   ```bash
   python -m filter gold
   python -m filter agree
   ```

   `agree` writes percent agreement, Cohen's kappa, and `disagreements.csv`. Fill `final_label` (0/1) for each disagreement, then run `agree` again. It writes `gold.csv` only when every disagreement has a final label. `sample.csv` records each sampled key's lingua stratum and inverse-probability sampling weight. The default target is 400, split 50/50 between lingua pass and reject when enough items exist. If a stratum is smaller, the sample uses all available items and reports the achieved counts.

3. Export manual AI batches. As soon as `gold` creates `sample.csv`, all sampled gold keys are included even before humans finish labels; lingua-rejected gold items are mixed with candidates using a fixed shuffle seed. Rerunning `export` appends only newly missing keys. Each Markdown batch includes the full prompt and `key<TAB>text` items. Original newlines and tabs are displayed as `⏎` and `⇥` in the batch only; stored comment text remains unchanged.

   ```bash
   python -m filter export
   ```

### Send one ZIP to each web-based AI agent

From the checkout root, run `python -m filter package`. This refreshes the export,
checks that all candidate and sampled-gold keys are present, and creates one
Git-ignored ZIP at `data/filtered_data/3_batches/<run_name>_web_agents_YYYY-MM-DD.zip`.
The ZIP contains `README.md`, `labeling_rules.md`, `manifest.csv`, and every
`batches/batch_NNN.md`. It has original comment text under opaque keys, but no
YouTube comment IDs, human labels, voter answers, config, or API key.

Upload the **same ZIP** independently to each of the three web agents. Tell
each agent: "Perform the task in README.md. Return one ZIP containing the answer
CSV files at its root. Your voter name is gpt_6_2_sol/claude_5_5_sonnet/gemini_hydrogen." Use the matching
name for each agent. Extract each returned ZIP into the corresponding
`data/filtered_data/4_votes/<voter>/` directory, then run `filter votes`.
Each agent must label every batch for a valid three-way majority vote. A partial
answer is acceptable only as a checkpoint; request the missing batches from the
same voter. The local validator lists missing and invalid keys. The current
2026-12-09 package (`ViGoMix_web_agents_2026-12-09.zip`) has 27,860 items across
93 batches of 300, so this may take multiple agent sessions. Its batches now carry the final prompt; the earlier prompt version is archived in `3_batches/archived_prompt_v1_20261209/`. Keep the ZIP and replies under `data/`, which is
Git-ignored, and share the text only with the intended annotators.

4. Paste each `3_batches/batch_NNN.md` into **three different AI chats**. Save each reply's CSV body, including its exact `key,code_mixed,pii` header, as:

   ```text
   data/filtered_data/4_votes/gpt_6_2_sol/batch_001.csv
   data/filtered_data/4_votes/claude_5_5_sonnet/batch_001.csv
   data/filtered_data/4_votes/gemini_hydrogen/batch_001.csv
   ```

   Save only the CSV body, without Markdown fences or commentary. Answer every key in every batch. Do not put a YouTube ID in a chat; batches contain only opaque keys. The folder aliases and reported model names are configured in `config.yaml`; preserve each voter’s model identity across batches.

5. Apply the lexical policy to the stored answers (no new LLM runs). The borrowing list and the `AI` rule were fixed after voting. `lexical` enforces them on every voter's `code_mixed` label, and never changes `pii`:

   - **borrowing rule:** if every English-evidence word in a comment is a listed borrowing, all voters get 0;
   - **AI rule:** if the comment uses `AI` (exact case), has Vietnamese diacritics, and is not shouted all-caps Vietnamese, all voters get 1 (lyrics-policy zeros stay 0).

   A word counts as English evidence when it is plain ASCII and cannot be read as an undiacritized Vietnamese syllable. Readable means it has Vietnamese syllable shape and is either a level-tone syllable (khen, xanh) or occurs with diacritics elsewhere in the corpus. Words in `vietnamese_abbreviations` and `names` are ignored; `english_if_diacritics` words (hi, oh, chat…) count when the comment uses diacritics. The first run copies the answers to `4_votes/before_lexical_policy/`, and every run starts from that copy, so rerunning is safe. Changed labels are listed in `4_votes/lexical_policy_adjustments.csv`. `--dry-run` reports counts without writing.

   ```bash
   python -m filter lexical --dry-run
   python -m filter lexical
   ```

6. Validate and vote. Check `4_votes/validation.csv` for malformed, unknown, duplicate, conflicting, and missing answers. A missing vote is never inferred. For each voter with missing keys, export new batches and send those batches to that voter, then rerun `votes`.

   ```bash
   python -m filter votes
   python -m filter export --missing gpt_6_2_sol
   python -m filter export --missing claude_5_5_sonnet
   python -m filter export --missing gemini_hydrogen
   python -m filter votes
   ```

   The `--missing` commands are only needed for voters that actually have missing keys. The console prints the exact command. `--allow-partial` permits a provisional vote from two identical `code_mixed,pii` pairs when the third is missing; these are marked `partial_agree`. Otherwise missing votes remain unresolved and never enter final outputs.

7. Read `results/filter/report.md`. It has six sections: summary; funnel with the number removed at each step; heuristic, lingua, and PII tables; post-vote label adjustments, summarizing every `4_votes/*_adjustments.csv` log (items, labels changed by direction and voter, and gold items affected, with a caution when gold items were changed); gold metrics; and voter behaviour. The report is generated by `votes`; do not edit it by hand. `report.json` has the same aggregates. The accuracy table treats code-mixed as positive and includes n, confusion counts, and a seeded 95% bootstrap interval for F1. Its main table is **unweighted on gold items with all three votes**; separate pass/reject stratum tables show the effect of stratified sampling. In those tables `—` marks a metric that is undefined, for example recall in a stratum with no gold positives. The full-pipeline row predicts 0 for lingua-rejected gold items. `2_gold/errors.csv` contains local text for qualitative review; reports contain no comment text or IDs. Before any votes, prefilter still writes a preliminary report; if `gold.csv` is absent, gold metrics say they are pending.

8. Re-check the development gold set under the frozen guideline. The original labels predate the lyrics rule and the borrowing list. `recheck` exports every development item whose text contains a listed borrowing or `AI`. Items are chosen by this rule, never by model errors. Labellers see blank, shuffled `key,text,label` files without the old labels. `recheckagree` computes agreement, writes `recheck/disagreements.csv`, and once all are adjudicated writes `recheck/gold.csv`. It then rebuilds `2_gold/gold.csv` from `gold_v1.csv` (the original labels, saved on first use) with the re-checked labels applied. Report section 5 states whether v1 or v2 labels are in use and how many changed. Rerunning the main `agree` keeps the re-check applied.

   ```bash
   python -m filter recheck        # writes 2_gold/recheck/annotator_A.csv, annotator_B.csv
   python -m filter recheckagree   # rerun after filling final_label in recheck/disagreements.csv
   python -m filter votes
   ```

9. Evaluate on a held-out test gold set. The development set in `2_gold/` shaped the guideline and the lexical policy, so its metrics are optimistic. After `votes`, draw a fresh sample that excludes every development key and is stratified by pipeline outcome (sizes and seed under `test_gold` in `config.yaml`):

   | Stratum | Population | Default sample | Estimates |
   |---|---|---:|---|
   | `final` | final corpus IDs | 300 | corpus precision |
   | `vote_negative` | lingua pass, ensemble 0, not PII-dropped | 200 | positives missed by the vote |
   | `lingua_reject` | stage-1 pass, lingua reject | 100 | positives missed by lingua |

   ```bash
   python -m filter testgold     # writes 2_gold_test/annotator_A.csv, annotator_B.csv, sample.csv
   python -m filter testagree    # kappa + disagreements.csv; rerun after adjudication → gold.csv
   python -m filter votes        # report section 6
   ```

   Annotators see only `key,text,label`, shuffled, with no stratum or model votes, and label by the frozen guideline in `PIPELINE.md`. Do not open `sample.csv`, `votes_merged.csv`, or `2_gold/errors.csv` while labelling. PII-dropped comments are outside the evaluation population: they never enter the corpus. The report weights each stratum by inverse sampling probability and uses a stratified bootstrap for 95% intervals. Model rows cover the voted population only. `testgold` refuses to overwrite existing files. **Do not change the guideline or `lexical_policy` based on test results**; a changed rule needs a new test sample.

10. Measure code-mixing: CMI (Das & Gambäck, 2014) and SPF (Pratapa et al., 2018), per comment, averaged over the final corpus. Tokens are words.
   - **Main segmenter: VnCoreNLP 1.2** (Vu et al., NAACL 2018 demo; RDRsegmenter, Nguyen et al., LREC 2018), the standard cited Vietnamese toolkit. It provides word segmentation and named-entity tags.
   - **Robustness check: underthesea 9.5.0** runs the same rules with a different segmenter.
   - Each word is tagged `vi`, `en` or `univ` by fixed, ordered rules, documented at the top of `code_mixing_metrics.py`. The rules use wordfreq frequencies and the same `lexical_policy` as the filter.
   - Punctuation, numbers and emoji are not tokens; `univ` (names, usernames, other strings) is excluded from both formulas.

   Reproducibility:
   - **One-time setup:** `bash corpus_metrics/vncorenlp/setup.sh` installs Java Temurin 21.0.13+9 per user with mise (no sudo). It fetches VnCoreNLP at commit `62bbc58f`, checks the jar and models against `corpus_metrics/vncorenlp/SHA256SUMS`, and compiles `corpus_metrics/vncorenlp/ViGoMixAnnotate.java`. That wrapper annotates one comment at a time, so comment boundaries are exact.
   - **Run-time checks:** the Java version, the repository commit and every model checksum are checked on each run, and the run stops on any difference. Python package versions are pinned in `requirements.txt` and also checked.
   - **Settings:** every setting is under `code_mixing_metrics` in `config.yaml`.
   - **Provenance:** `results/filter/cmi_spf.json` records SHA-256 of every model, word list, input, the config, the vocabulary, the wrapper and the output.
   - **Verify:** `--verify` rebuilds without writing and checks the result is byte-identical.
   - **Privacy:** the temporary comment-text files live under `data/` and are deleted after each run.

   The tagger is validated against human token labels: 100 comments (seed 4032) tagged blind by two annotators under `5_token_gold/GUIDELINE.md`. `cmivalidate` reports annotator κ, tagger accuracy and per-class F1, and CMI/SPF from the human tags vs the tagger.

   ```bash
   bash corpus_metrics/vncorenlp/setup.sh                                  # once: Java + VnCoreNLP + wrapper
   python -m pip install -r corpus_metrics/requirements.txt
   python -m corpus_metrics cmi                          # ~1 min; cmi_spf.json, cmi_spf_per_comment.csv
   python -m corpus_metrics cmi --verify                 # rebuild and compare byte for byte
   python -m corpus_metrics cmi --segmenter underthesea  # ~3 min; robustness_underthesea + agreement
   python -m corpus_metrics cmisample                    # 5_token_gold/annotator_A.csv, annotator_B.csv, auto_tags.csv
   python -m corpus_metrics cmisample --verify           # the sample and its tokens rebuild identically
   python -m corpus_metrics cmivalidate                  # kappa + disagreements.csv; rerun after filling final_label
   ```

Completed final files are `data/filtered_data/id/<run_name>.csv` (`id` only) and `data/filtered_data/id_readed/<run_name>.csv` (`id,text`, original text). Only stage-1-safe, lingua-pass, positive-ensemble, LLM-PII-safe comments enter them. Gold lingua rejects never enter just because an LLM voted 1. Rerunning `votes` updates only the configured run-name files; other final files are left alone.

## Label definition shared by humans and LLMs

**1 = code-mixed:** Mainly Vietnamese with a clear English insertion, such as a word or abbreviation used as English, or a phrase or clause with English grammar.

**0 = not code-mixed:** Mainly English or another language, or Vietnamese (including without diacritics) with no clear English insertion. Proper names, titles, and conventional borrowings alone receive 0.

**Loanwords:** Treat `ok`, `oke`, `video`, `vid`, `tivi`, `tv`, `meme`, `review`, `vlog`, `game`, `clip`, `camera`, `MC`, `rap`, `rapper`, `hot`, and `top` (with plural forms) as borrowings when used in Vietnamese syntax or as standalone responses. The abbreviation `AI` counts as English; the Vietnamese word *ai* ("who") does not. The list was fixed on 2026-12-09 from the human gold labels and is stored under `lexical_policy` in `config.yaml`. When such a term belongs to an English phrase or clause inserted into a mainly Vietnamese comment, assign 1 based on the English phrase or clause. The same policy applies to human and AI labels. Use the full comment as the unit and infer the main language from the clauses and their message. Assign 0 if Vietnamese is not clearly the main language or an English insertion is ambiguous. Treat complete names as a single unit, including product variants and titles. Apply ViGoMix’s predefined lexical policy to technical and domain terms. Exclude listed borrowings when used as ordinary Vietnamese. Outside names and explicit exemptions, count a term when context shows clear use in its English technical sense, even in Vietnamese syntax. For example, Turbo S in Porsche 911 Turbo S is part of the name, while turbo used to describe a technical feature can count.
- Lyrics are a special case. If the comment reproduces song lyrics that contain both Vietnamese and English, but provides no independent reaction, evaluation, opinion, or other message about the excerpt, assign code_mixed=0. Do not count language switching that occurs only inside reproduced lyrics as the commenter’s code-mixing. This applies whether the comment contains a whole song or a standalone lyric block. If the commenter quotes a lyric excerpt as part of their own mainly Vietnamese message to express a feeling, reaction, evaluation, or opinion, assign code_mixed=1 when the quoted excerpt contains English used as English. Keep the commenter’s message separate from the quoted lyric: a song title or a lyric excerpt alone does not count. For example, a standalone bilingual lyric block such as [Vietnamese lyric line] / [English lyric line] receives 0; Mình thích câu [English lyric line] vì nghe rất buồn receives 1. An English insertion outside the lyrics is judged by the ordinary rules above.

English quotations that contribute to the message can count, while titles and references alone receive 0. See [the human annotation guideline](../PIPELINE.md#4-build-the-human-annotated-gold-set) and [the AI prompt](prompt.md) for examples.

**PII definition:** a private individual's real name, username/handle, address, contact information, account/ID number, or workplace/school tied to a named person. Public figures discussed in the content (artists, YouTubers, politicians, or the video's creator) are not PII by themselves. When uncertain, the LLM prompt asks for `pii=1`. This is a policy choice for the team to confirm.

## Exact screening rules and limits

Stage 1 applies these first-failure reasons in order: `unavailable`, `duplicate_text`, `has_link`, `emoji_or_symbol_only`, `too_short`, `pii`. Duplicate text is normalized only for comparison (casefold plus collapsed whitespace); **kept text is never rewritten**. The default short rule drops word count ≤10, matching VietMix. The report includes min, quartiles, max, and percentages ≤5/10/15 words to help choose a YouTube threshold.

The regex PII screen looks for normal/obfuscated email, Vietnamese and generic phone-like numbers, long digit runs, @handles, social-profile references, and marker words configured in `config.yaml` (`số tk`, `stk`, `cccd`, `zalo`, etc.). Digit candidates require at least 9 digits by default; a nearby currency or view-count unit suppresses an obvious price/count, while years and timestamps are too short. The rule errs toward dropping, but regex cannot reliably identify private names. PII type counts are aggregate only. A comment caught by an earlier rule may also contain detected PII; the report distinguishes **actual `pii`-reason drops** from all detections.

Lingua is built once for Vietnamese and English with preloaded models. Vietnamese evidence is a Vietnamese diacritic or whole-text Vietnamese confidence ≥`vi_min_conf` (default 0.10). English evidence is ≥`min_en_tokens` (default 1) tokens of at least two letters with English confidence ≥`en_token_conf` (default 0.55). To protect recall, undiacritized text with Vietnamese confidence ≥0.10 passes even if no English token meets the threshold. This admits some monolingual Vietnamese to the LLMs intentionally. Fully English text can still be misclassified; the gold table measures actual performance. Confirm these thresholds after viewing gold recall.

The default PII vote rule is `any`: one flag from a fully voted item drops it. The optional `majority` rule requires at least two flags; it may retain an item one voter considered PII, so the team must explicitly accept that weaker policy before using it. LLM PII decisions are independent of code-mixing votes. Regex PII comments are **never** sent to an LLM. We drop whole comments instead of masking: published IDs rehydrate to unedited YouTube text, so local masking would not protect anyone.

YouTube comments can be edited after collection. A future viewer that rehydrates final IDs must run the same `pii_types()` check on **freshly fetched text** and hide any newly failing comment. The current scraper reader caches earlier text, so its CSV is not a live privacy guarantee. Keep `id_readed/` local and do not publish it.

## Reproducibility and deviations from VietMix

VietMix used Threads posts, a ≤10-word heuristic, lingua, and a three-model majority vote; its Table 7 reported 40.78% recall for lingua alone. This version uses YouTube comments, a configurable exact-text dedupe to reduce copied spam, whole-comment PII drops instead of redaction because the corpus is ID-only, regex PII screening **before** manual LLM chats, a two-annotator gold set drawn from our own YouTube data with kappa/adjudication, and manual pasted batches instead of API calls. See the [paper](https://aclanthology.org/2026.eacl-long.342.pdf) for the source methodology.

`prefilter` refuses to replace existing gold or batch work. If you change a threshold after exporting, first archive or remove the relevant numbered intermediate folders under `data/filtered_data/`, then rerun the steps in order; do not mix old votes with new batches. The filter writes no scratch files outside `data/`, `results/filter/`, or the existing `scraper/logs/`.
