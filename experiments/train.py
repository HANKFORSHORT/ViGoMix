"""Train one model on one task and seed, then save per-comment probabilities. Runs on Kaggle (GPU).

Tasks
  vigoemotions   train/val on ViGoEmotions; predict ViGoEmotions test (reproduction) and every ViGoMix
                 comment (Test 2a: scored per CMI bin later)
  test1          train/val/test from the ViGoMix 8/1/1 split (Test 1)
  cv             round r of 5-fold CV on ViGoMix; predict the held-out fold (Test 2b, Test 3)

Protocols (config.json -> protocols, chosen with --protocol)
  test1          their setup unchanged: 12 epochs, best val epoch kept (Test 1)
  ext            Test 2 / Test 3: up to 16 epochs (schedule over 16), early stopping with patience 3 on val
                 macro F1; everything else as test1

Preprocessing (--preprocess): scenario1 (theirs), keep_english (scenario1, but English words are neither
rewritten by the teencode dictionary nor stripped of a doubled letter: theirs turns good into god),
raw (no cleaning; whitespace collapsed), visolex (Scenario 3 of ViGoEmotions: text normalized beforehand by ViSoLex,
read from vigomix/visolex_texts.csv, then lowercased only, as their *_s3 notebooks). Word segmentation follows each model (config.json -> models.segment):
pyvi for the seven ViGoEmotions models as theirs, none for BamiBERT and mmBERT, which read raw text.

The training loop follows the ViGoEmotions notebooks (commit 09b082d). Differences are listed in
config.json -> training and recorded in every run.json: dynamic padding, fixed seeds, and keeping the best
epoch in memory instead of torch.save. Precision is fp32 as theirs (config.json -> training.precision).
Every model loads the Hugging Face commit pinned in config.json -> models.revision.
"""
from __future__ import annotations

import os

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")   # must precede CUDA init for determinism
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import argparse
import copy
import csv
import hashlib
import json
import platform
import random
import sys
import time
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, Dataset

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from preprocess import Preprocessor  # noqa: E402


# ---------------------------------------------------------------- data
def parse_labels(s: str, n: int) -> np.ndarray:
    """ViGoEmotions and the bundle store labels as '[0, 13]' (indices in label_dict order)."""
    v = np.zeros(n, dtype=np.float32)
    for x in s.replace("[", "").replace("]", "").split(","):
        if x.strip():
            v[int(x)] = 1.0
    return v


def load_task(task: str, vg: Path, mix_dir: Path, round_: int | None, smoke: bool) -> dict[str, pd.DataFrame]:
    """Return {'train', 'val', and one or more prediction sets}; each frame has id, text, labels."""
    mix = pd.read_csv(mix_dir / "vigomix.csv", dtype=str, keep_default_na=False)
    if task == "vigoemotions":
        sets = {name: pd.read_csv(vg / f"{name}.csv", dtype=str, keep_default_na=False) for name in ("train", "val", "test")}
        sets["vigomix_all"] = mix
    elif task == "test1":
        sets = {name: mix[mix.test1 == name] for name in ("train", "val", "test")}
    elif task == "cv":
        col = f"cv_r{round_}"
        sets = {name: mix[mix[col] == name] for name in ("train", "val", "test")}
    else:
        raise ValueError(task)
    check_split(task, mix, sets)
    sets = {k: v[["id", "text", "labels"]].reset_index(drop=True) for k, v in sets.items()}
    if smoke:
        sets = {k: v.head(96 if k == "train" else 48) for k, v in sets.items()}
    return sets


def check_split(task: str, mix: pd.DataFrame, sets: dict[str, pd.DataFrame]) -> None:
    """Stop before training if a split leaks: train, val and test share no id, and for cv the five test
    folds are exactly cv_fold 0-4 and together cover every ViGoMix comment once."""
    if mix.id.duplicated().any():
        raise ValueError("vigomix.csv repeats an id")
    names = ("train", "val", "test")
    for a in range(3):
        for b in range(a + 1, 3):
            shared = set(sets[names[a]].id) & set(sets[names[b]].id)
            if shared:
                raise ValueError(f"{task}: {len(shared)} ids in both {names[a]} and {names[b]}")
    if task in ("test1", "cv"):
        if sum(len(sets[n]) for n in names) != len(mix):
            raise ValueError(f"{task}: train + val + test do not cover vigomix.csv")
    if task == "cv":
        fold = mix.cv_fold.astype(int)
        if sorted(fold.unique()) != [0, 1, 2, 3, 4]:
            raise ValueError("cv_fold must take the values 0-4")
        for r in range(5):
            col = mix[f"cv_r{r}"]
            if not col.isin(names).all() or not ((col == "test") == (fold == r)).all():
                raise ValueError(f"cv_r{r}: its test set is not fold {r}")


def visolex_texts(sets: dict[str, pd.DataFrame], task: str, mix_dir: Path) -> dict[str, pd.DataFrame]:
    """Swap each comment's text for its ViSoLex-normalized form (visolex_normalize.py); every id must be found."""
    norm = pd.read_csv(mix_dir / "visolex_texts.csv", dtype=str, keep_default_na=False)
    lookup = {(c, i): t for c, i, t in zip(norm.corpus, norm.id, norm.text)}
    out = {}
    for name, df in sets.items():
        corpus = "vigoemotions" if task == "vigoemotions" and name != "vigomix_all" else "vigomix"
        missing = [i for i in df.id if (corpus, i) not in lookup]
        if missing:
            raise ValueError(f"visolex_texts.csv lacks {len(missing)} {corpus} ids of set {name}, e.g. {missing[0]}")
        out[name] = df.assign(text=[lookup[(corpus, i)] for i in df.id])
    return out


class SentimentDataset(Dataset):
    """As theirs: pyvi word segmentation, then the model tokenizer with truncation at max_len.
    Padding is done per batch in collate (theirs: padding='max_length'; the attention mask makes them equal)."""

    def __init__(self, texts, labels, tokenizer, max_len, prefix, segment):
        self.labels = torch.tensor(np.stack(labels), dtype=torch.float32)
        self.enc = []
        for text in texts:
            text = segment(text)            # tokenize(text) in their __getitem__
            text = prefix + text            # ViT5 only: 'classification: '
            e = tokenizer.encode_plus(text, truncation=True, add_special_tokens=True, max_length=max_len,
                                      return_attention_mask=True, return_token_type_ids=False)
            self.enc.append(e["input_ids"])

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        return self.enc[idx], self.labels[idx]


def make_collate(pad_id: int):
    def collate(batch):
        ids, labels = zip(*batch)
        width = max(len(x) for x in ids)
        input_ids = torch.full((len(ids), width), pad_id, dtype=torch.long)
        mask = torch.zeros((len(ids), width), dtype=torch.long)
        for i, x in enumerate(ids):
            input_ids[i, : len(x)] = torch.tensor(x)
            mask[i, : len(x)] = 1
        return input_ids, mask, torch.stack(labels)
    return collate


# ---------------------------------------------------------------- model (their ModelSentimentClassifier)
class ModelSentimentClassifier(nn.Module):
    def __init__(self, n_classes: int, spec: dict, training: dict):
        super().__init__()
        from transformers import AutoConfig, AutoModel, T5EncoderModel
        self.pooling = spec["pooling"]
        if spec.get("t5_encoder"):
            self.backbone = T5EncoderModel.from_pretrained(spec["hf"], revision=spec["revision"])   # as theirs: no override
        else:
            # BERT-style configs take hidden/attention dropout; ModernBERT names them differently (dropout_keys).
            keys = spec.get("dropout_keys", ["hidden_dropout_prob", "attention_probs_dropout_prob"])
            config = AutoConfig.from_pretrained(spec["hf"], revision=spec["revision"],
                                                **{k: training["encoder_dropout"] for k in keys})
            self.backbone = AutoModel.from_pretrained(spec["hf"], revision=spec["revision"], config=config)
        self.drop = nn.Dropout(p=training["head_dropout"])
        self.fc = nn.Linear(self.backbone.config.hidden_size if hasattr(self.backbone.config, "hidden_size")
                            else self.backbone.config.d_model, n_classes)

    def forward(self, input_ids, attention_mask):
        outputs = self.backbone(input_ids=input_ids, attention_mask=attention_mask, return_dict=True)
        if self.pooling == "first_token":      # BARTpho, ViT5, mmBERT: first position of last_hidden_state
            output = outputs.last_hidden_state[:, 0, :]
        else:                                  # BERT-style: pooler_output
            output = outputs.pooler_output
        return self.fc(self.drop(output))


# ---------------------------------------------------------------- loops
def set_seed(seed: int) -> torch.Generator:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True, warn_only=True)
    g = torch.Generator()
    g.manual_seed(seed)
    return g


def predict(model, loader, device, amp_dtype):
    model.eval()
    probs, targets = [], []
    with torch.no_grad():
        for input_ids, mask, y in loader:
            with torch.autocast(device_type=device.type, dtype=amp_dtype, enabled=amp_dtype is not None):
                logits = model(input_ids.to(device), mask.to(device))
            probs.append(torch.sigmoid(logits.float()).cpu().numpy())
            targets.append(y.numpy())
    return np.vstack(probs), np.vstack(targets)


def macro_f1(targets, probs, threshold):
    # As their train/eval loops: sklearn macro F1 over all 28 columns (zero_division default -> 0).
    return float(f1_score(targets.astype(int), (probs >= threshold).astype(int), average="macro", zero_division=0))


def write_probs(path: Path, ids, probs, labels):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id"] + labels)
        for i, row in zip(ids, probs):
            w.writerow([i] + [f"{p:.6f}" for p in row])


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args) -> None:
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    training = {**cfg["training"], **cfg["protocols"][args.protocol]}
    spec, labels = cfg["models"][args.model], cfg["labels"]
    n_labels = len(labels)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "run.json").exists() and not args.smoke:
        print(f"[skip] {out} already has run.json")
        return

    from pyvi.ViTokenizer import tokenize as pyvi_tokenize
    from transformers import AutoTokenizer, get_scheduler

    vg, mix_dir = Path(args.vigoemotions), Path(args.vigomix)
    skip, protect = frozenset(), frozenset()
    if args.preprocess == "keep_english":
        def words(name):
            return frozenset(w for w in (mix_dir / name).read_text(encoding="utf-8").split() if w)
        skip, protect = words("teencode_english_keys.txt"), words("english_double_letter_words.txt")
    pre = Preprocessor(vg, skip, protect)  # their assets ship with the ViGoEmotions dataset
    clean = (lambda t: " ".join(t.split())) if args.preprocess == "raw" else pre.clean_text
    if args.preprocess == "visolex":
        clean = str.lower                 # their *_s3 notebooks: clean_text(text) = text.lower()
    segment = pyvi_tokenize if spec.get("segment", True) else (lambda t: t)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    precision = spec.get("precision", training["precision"])
    amp_dtype = torch.float16 if (precision == "fp16" and device.type == "cuda") else None
    gen = set_seed(args.seed)

    t0 = time.time()
    sets = load_task(args.task, vg, mix_dir, args.round, args.smoke)
    if args.preprocess == "visolex":
        sets = visolex_texts(sets, args.task, mix_dir)
    tokenizer = AutoTokenizer.from_pretrained(spec["hf"], revision=spec["revision"], use_fast=spec["use_fast"])
    prefix = spec.get("prefix", "")
    datasets = {}
    for name, df in sets.items():
        texts = [clean(t) for t in df.text]
        ys = [parse_labels(s, n_labels) for s in df.labels]
        datasets[name] = SentimentDataset(texts, ys, tokenizer, training["max_len"], prefix, segment)
    print(f"[data] {args.task} {args.model} seed={args.seed} round={args.round} "
          + " ".join(f"{k}={len(v)}" for k, v in datasets.items()) + f" ({time.time() - t0:.0f}s)")

    collate = make_collate(tokenizer.pad_token_id)
    bs = spec["batch_size"]
    train_loader = DataLoader(datasets["train"], batch_size=bs, shuffle=True, generator=gen, collate_fn=collate)
    eval_loaders = {k: DataLoader(v, batch_size=bs, shuffle=False, collate_fn=collate)
                    for k, v in datasets.items() if k != "train"}

    model = ModelSentimentClassifier(n_labels, spec, training).to(device)
    epochs = 1 if args.smoke else training["epochs"]
    patience = training.get("early_stopping_patience")      # None in protocol test1 (theirs: no early stop)
    optimizer = torch.optim.AdamW(model.parameters(), lr=training["lr"])
    lr_scheduler = get_scheduler("linear", optimizer=optimizer, num_warmup_steps=len(train_loader),
                                 num_training_steps=len(train_loader) * epochs)
    label_counts = datasets["train"].labels.sum(dim=0)
    n_train = len(datasets["train"])
    # Theirs: (N - n_i) / n_i. A label absent from training would divide by zero; count it as 1 and record it.
    absent = [labels[i] for i in range(n_labels) if label_counts[i] == 0]
    pos_weight = ((n_train - label_counts) / label_counts.clamp(min=1)).to(device)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    scaler = torch.amp.GradScaler("cuda", enabled=amp_dtype is not None)

    history, best_f1, best_state, best_epoch, stopped_early = [], -1.0, None, None, False
    for epoch in range(epochs):
        model.train()
        te = time.time()
        losses, tr_probs, tr_targets = [], [], []
        lr_now = optimizer.param_groups[0]["lr"]
        for input_ids, mask, y in train_loader:
            input_ids, mask, y = input_ids.to(device), mask.to(device), y.to(device)
            optimizer.zero_grad()
            with torch.autocast(device_type=device.type, dtype=amp_dtype, enabled=amp_dtype is not None):
                logits = model(input_ids, mask)
            loss = loss_fn(logits.float(), y)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=training["clip_grad_norm"])
            scaler.step(optimizer)
            scaler.update()
            lr_scheduler.step()
            losses.append(loss.item())
            tr_probs.append(torch.sigmoid(logits.detach().float()).cpu().numpy())
            tr_targets.append(y.cpu().numpy())
        train_f1 = macro_f1(np.vstack(tr_targets), np.vstack(tr_probs), training["threshold"])
        val_probs, val_targets = predict(model, eval_loaders["val"], device, amp_dtype)
        val_loss = float(nn.functional.binary_cross_entropy_with_logits(
            torch.logit(torch.tensor(val_probs).clamp(1e-7, 1 - 1e-7)), torch.tensor(val_targets),
            pos_weight=pos_weight.cpu()).item())
        val_f1 = macro_f1(val_targets, val_probs, training["threshold"])
        improved = val_f1 > best_f1                      # theirs: if val_f1 > best_f1: save
        if improved:
            best_f1, best_epoch = val_f1, epoch + 1
            best_state = {k: v.detach().to("cpu", copy=True) for k, v in model.state_dict().items()}
        history.append({"epoch": epoch + 1, "lr_start": lr_now, "train_loss": float(np.mean(losses)),
                        "train_macro_f1": train_f1, "val_loss": val_loss, "val_macro_f1": val_f1,
                        "best": improved, "seconds": round(time.time() - te, 1)})
        print(f"[epoch {epoch + 1}/{epochs}] loss={np.mean(losses):.4f} train_f1={train_f1:.4f} "
              f"val_f1={val_f1:.4f}{' *' if improved else ''} ({time.time() - te:.0f}s)", flush=True)
        if patience and epoch + 1 - best_epoch >= patience:
            stopped_early = epoch + 1 < epochs
            print(f"[early stop] no val improvement for {patience} epochs", flush=True)
            break

    model.load_state_dict(best_state)
    for name, loader in eval_loaders.items():
        probs, _ = predict(model, loader, device, amp_dtype)
        write_probs(out / f"pred_{name}.csv", sets[name].id.tolist(), probs, labels)
    pd.DataFrame(history).to_csv(out / "history.csv", index=False)

    record = {
        "task": args.task, "protocol": args.protocol, "model": args.model, "hf": spec["hf"], "seed": args.seed,
        "round": args.round, "preprocess": args.preprocess, "word_segmentation": "pyvi" if spec.get("segment", True)
        else "none", "smoke": args.smoke,
        "best_epoch": best_epoch, "best_val_macro_f1": best_f1, "epochs": epochs, "epochs_run": len(history),
        "early_stopping_patience": patience, "stopped_early": stopped_early,
        "sizes": {k: len(v) for k, v in datasets.items()},
        "labels_absent_from_train": absent,
        "precision": "fp16" if amp_dtype is not None else "fp32",
        # What the encoder really uses: a key a config does not define (BART has no hidden_dropout_prob) is ignored.
        "dropout_effective": {"head": training["head_dropout"],
                              **{k: v for k, v in sorted(model.backbone.config.to_dict().items())
                                 if "dropout" in k and isinstance(v, (int, float))}},
        "hf_revision_requested": spec["revision"],
        "deviations_from_their_code": ["dynamic padding (theirs: max_length)", "fixed seeds + deterministic mode",
                                       "best epoch kept in memory (theirs: torch.save)"]
                                      + (["fp16 autocast (theirs: fp32)"] if amp_dtype is not None else []),
        "hf_commit": getattr(model.backbone.config, "_commit_hash", None),
        "versions": {"python": platform.python_version(), "torch": torch.__version__,
                     **{p: _version(p) for p in ("transformers", "tokenizers", "sentencepiece", "scikit-learn", "pyvi", "emoji",
                                                "numpy", "pandas")}},
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "config_sha256": sha256(HERE / "config.json"),
        "inputs_sha256": {p.name: sha256(p) for p in sorted(vg.glob("*.csv")) + [mix_dir / "vigomix.csv"]},
        "outputs_sha256": {p.name: sha256(p) for p in sorted(out.glob("pred_*.csv"))},
        "seconds_total": round(time.time() - t0, 1),
    }
    (out / "run.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[done] {out} best_epoch={best_epoch} val_f1={best_f1:.4f} ({record['seconds_total']:.0f}s)")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--task", required=True, choices=["vigoemotions", "test1", "cv"])
    p.add_argument("--model", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--round", type=int, default=None)
    p.add_argument("--vigoemotions", required=True, help="folder of the ViGoEmotions dataset (csv + assets)")
    p.add_argument("--vigomix", required=True, help="folder holding vigomix.csv")
    p.add_argument("--out", required=True)
    p.add_argument("--preprocess", default="scenario1", choices=["scenario1", "keep_english", "raw", "visolex"])
    p.add_argument("--protocol", default="test1", choices=["test1", "ext"])
    p.add_argument("--smoke", action="store_true", help="96 train rows, 1 epoch: checks the model runs")
    args = p.parse_args()
    if args.task == "cv" and args.round is None:
        p.error("--round is required for task cv")
    run(args)


if __name__ == "__main__":
    main()
