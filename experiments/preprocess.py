"""Scenario 1 text preprocessing, copied from the ViGoEmotions notebooks (commit 09b082d, model/ViSoBERT.ipynb,
cells 10 and 15), with file paths made arguments. The logic is unchanged.

The keep_english variant (not in their code, Test 3) adds two exceptions for English words, both off by default:
- skip_teencode_keys: teencode entries that rewrite an English word (thanks -> cảm ơn) are not applied;
- protect_words: their remove_duplicate_chars drops every doubled letter (good -> god, chill -> chil). A word
  that, with runs of three or more letters cut to two, is in protect_words keeps its doubled letter
  (goood -> good); other words are deduplicated as theirs.
With both empty the output is theirs, character for character.
"""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import emoji


class Preprocessor:
    def __init__(self, assets: Path, skip_teencode_keys: frozenset[str] = frozenset(),
                 protect_words: frozenset[str] = frozenset()):
        self.protect_words = protect_words
        self.pattern_dict = json.loads((assets / "patterns.json").read_text(encoding="utf-8"))
        teen_dict = {}
        content = (assets / "teencode4.txt").read_text(encoding="utf-8")
        for line in content.split("\n"):
            if line.strip():  # check if not empty line
                elements = line.split("\t")
                if len(elements) >= 2:
                    teen_dict.update({elements[0]: elements[1]})
        self.teen_dict = {k: v for k, v in teen_dict.items() if k not in skip_teencode_keys}
        # Same regexes as theirs, compiled once (they recompile per call; the result is identical).
        self._teen = [(re.compile(r"\b{}\b".format(re.escape(old))), new) for old, new in self.teen_dict.items()]

    def normalize_pattern(self, text):
        """:)))) -> :))"""
        for pattern, replacement in self.pattern_dict.items():
            text = re.sub(pattern=pattern, repl=replacement, string=text)
        return text

    @staticmethod
    def remove_duplicate_chars(text):
        """Apply for alphabet only. Ex: cườiiiiii -> cười"""
        prev_char = None
        result = []
        for char in text:
            if char.isalpha() and prev_char == char:
                continue
            prev_char = char
            result.append(char)
        return "".join(result)

    @staticmethod
    def remove_duplicate_emoji(text):
        """😄😄😄😄 -> 😄"""
        result = []
        prev_emoji = None
        for char in text:
            if char in emoji.EMOJI_DATA:
                if char == prev_emoji:
                    continue
                prev_emoji = char
            else:
                prev_emoji = None
            result.append(char)
        return "".join(result)

    def replace_teencode(self, text):
        for pattern, new_word in self._teen:
            text = pattern.sub(new_word, text)
        return text

    def dedup_keep_english(self, text):
        """remove_duplicate_chars, except that protected English words keep one doubled letter."""
        out = []
        for is_alpha, group in itertools.groupby(text, str.isalpha):   # the same letter runs theirs works on
            run = "".join(group)
            if is_alpha:
                two = re.sub(r"(.)\1{2,}", r"\1\1", run)
                run = two if two in self.protect_words else self.remove_duplicate_chars(run)
            out.append(run)
        return "".join(out)

    def clean_text(self, text):
        text = text.lower()
        text = self.normalize_pattern(text)
        text = self.dedup_keep_english(text) if self.protect_words else self.remove_duplicate_chars(text)
        text = self.remove_duplicate_emoji(text)
        text = self.replace_teencode(text)
        # text = replacing_emojis(text)   # Scenario 2 only; off in Scenario 1

        # remove new line char '\n'
        text = re.sub(r"(?<![.,!?;:])\n", r". ", text)  # newline -> period + space if no punctuation
        text = re.sub(r"\n([.,!?;:])?", r" \1", text)  # newline with punctuation

        # Add spaces around punctuation marks (no exceptions).
        punctuation = r"([.,!?;:])"
        text = re.sub(punctuation, r" \1 ", text)

        # remove extra spaces
        text = re.sub(r"\s+", " ", text).strip()
        return text
