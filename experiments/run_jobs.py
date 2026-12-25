"""Run a list of training jobs on Kaggle, one queue per GPU (Kaggle 'T4 x2' gives two GPUs).

    python run_jobs.py --tasks test1 --models visobert phobert --seeds 1 2 3
    python run_jobs.py --tasks cv --models visobert --seeds 1 --rounds 0 1 2 3 4
    python run_jobs.py --tasks vigoemotions test1 --models all --smoke     # check every model loads and runs
    python run_jobs.py --protocol ext --tasks vigoemotions cv --task-seeds vigoemotions=1,2,3 cv=1,2 --models all
    python run_jobs.py --protocol ext --tasks cv --preprocess raw keep_english --seeds 1 --models visobert

Inputs: three Kaggle datasets made from vigoemotions.zip, vigomix.zip and test1.zip / test2.zip (this code).
A job whose output folder already holds run.json is skipped, so a notebook can be rerun after a timeout
(attach the previous version's output with --resume-from to copy finished jobs first).
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_dir(marker: str, given: str | None) -> Path:
    """Folder holding `marker`: the given path, else the first match under /kaggle/input (mount paths vary)."""
    if given:
        return Path(given)
    hits = sorted(Path("/kaggle/input").glob(f"**/{marker}"))
    if not hits:
        raise FileNotFoundError(f"{marker} not found under /kaggle/input: attach the dataset")
    return hits[0].parent


def check_manifest(root: Path) -> None:
    """Every dataset zip carries MANIFEST.sha256; stop if any file differs from it."""
    bad = []
    for line in (root / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            bad.append(name)
    if bad:
        raise RuntimeError(f"{root}: files differ from MANIFEST.sha256: {bad}")
    print(f"[input] {root}: all files match MANIFEST.sha256")


def job_dir(out: Path, task, model, seed, round_, preprocess, smoke, protocol="test1") -> Path:
    """runs/<task>[_<protocol>][_<preprocess>]/<model>/seed<s>[_r<k>]; protocol test1 and scenario1 add nothing."""
    name = f"seed{seed}" + (f"_r{round_}" if round_ is not None else "")
    variant = ("" if protocol == "test1" else f"_{protocol}") + ("" if preprocess == "scenario1" else f"_{preprocess}")
    return out / ("smoke" if smoke else "runs") / f"{task}{variant}" / model / name


def main() -> int:
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", nargs="+", required=True, choices=["vigoemotions", "test1", "cv"])
    p.add_argument("--models", nargs="+", required=True, help=f"'all' or any of {list(cfg['models'])}")
    p.add_argument("--seeds", nargs="+", type=int, default=cfg["training"]["seeds"])
    p.add_argument("--rounds", nargs="+", type=int, default=list(range(cfg["cv_folds"])))
    p.add_argument("--preprocess", nargs="+", default=["scenario1"], choices=["scenario1", "keep_english", "raw", "visolex"])
    p.add_argument("--protocol", default="test1", choices=list(cfg["protocols"]))
    p.add_argument("--task-seeds", nargs="*", default=[], metavar="TASK=S1,S2",
                   help="per-task seeds, overriding --seeds for that task, e.g. vigoemotions=1,2,3 cv=1,2")
    p.add_argument("--out", default="/kaggle/working/outputs")
    p.add_argument("--resume-from", default=None, help="folder with a previous outputs/ to copy finished jobs from")
    p.add_argument("--gpus", type=int, default=None, help="default: all visible GPUs")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--vigoemotions", default=None, help="default: found under /kaggle/input by teencode4.txt")
    p.add_argument("--vigomix", default=None, help="default: found under /kaggle/input by vigomix.csv")
    args = p.parse_args()
    models = list(cfg["models"]) if args.models == ["all"] else args.models
    unknown = set(models) - set(cfg["models"])
    if unknown:
        p.error(f"unknown models {unknown}")

    vg = find_dir("teencode4.txt", args.vigoemotions)
    mix = find_dir("vigomix.csv", args.vigomix)
    for d in (vg, mix, HERE):
        check_manifest(d)
    out = Path(args.out)
    if args.resume_from:
        for run_json in Path(args.resume_from).glob("**/run.json"):
            rel = run_json.parent.relative_to(Path(args.resume_from))
            dst = out / rel
            if not (dst / "run.json").exists():
                shutil.copytree(run_json.parent, dst, dirs_exist_ok=True)
                print(f"[resume] copied {rel}")

    task_seeds = {}
    for item in args.task_seeds:
        task, _, seeds = item.partition("=")
        if task not in args.tasks or not seeds:
            p.error(f"--task-seeds {item!r}: expected TASK=S1,S2 with TASK in --tasks")
        task_seeds[task] = [int(x) for x in seeds.split(",")]

    jobs = []
    for task in args.tasks:
        seeds = task_seeds.get(task, args.seeds)
        rounds = (args.rounds[:1] if args.smoke else args.rounds) if task == "cv" else [None]
        for preprocess, model, seed, round_ in itertools.product(args.preprocess, models,
                                                                 seeds[:1] if args.smoke else seeds, rounds):
            d = job_dir(out, task, model, seed, round_, preprocess, args.smoke, args.protocol)
            if (d / "run.json").exists() and not args.smoke:
                continue
            cmd = [sys.executable, str(HERE / "train.py"), "--task", task, "--model", model,
                   "--seed", str(seed), "--vigoemotions", str(vg), "--vigomix", str(mix), "--out", str(d),
                   "--preprocess", preprocess, "--protocol", args.protocol]
            if round_ is not None:
                cmd += ["--round", str(round_)]
            if args.smoke:
                cmd.append("--smoke")
            jobs.append((d, cmd))
    print(f"[plan] {len(jobs)} job(s) to run")

    import torch
    n_gpu = args.gpus if args.gpus is not None else max(torch.cuda.device_count(), 1)
    queues = [jobs[i::n_gpu] for i in range(n_gpu)]
    procs = []
    for gpu, queue in enumerate(queues):
        if not queue:
            continue
        script = "\n".join(
            f"mkdir -p {_q(str(d))} && {' '.join(map(_q, cmd))} > {_q(str(d / 'log.txt'))} 2>&1 || echo FAILED {_q(str(d))}"
            for d, cmd in queue)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu)}
        procs.append(subprocess.Popen(["bash", "-c", script], env=env))
        print(f"[gpu {gpu}] {len(queue)} job(s)")
    t0 = time.time()
    for proc in procs:
        proc.wait()
    done = sum((d / "run.json").exists() for d, _ in jobs)
    print(f"[finished] {done}/{len(jobs)} job(s) wrote run.json in {(time.time() - t0) / 60:.1f} min")
    for d, _ in jobs:
        if not (d / "run.json").exists():
            print(f"[failed] {d} -- last lines of log.txt:")
            log = d / "log.txt"
            print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]) if log.exists() else "(no log)")
    return 0 if done == len(jobs) else 1


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


if __name__ == "__main__":
    raise SystemExit(main())
