# Code-mixing annotation guidelines

```text
Two annotators label independently → resolve disagreements → gold set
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

```text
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

Review personal information separately. Exclude a comment if any model flags it for personal information. See [the filtering prompt](../prompts/filtering.md) for the exact instructions.
