"""Iterative multilabel stratification (Sechidis, Tsoumakas & Vlahavas, ECML-PKDD 2011).

Deterministic: same matrix, ratios and seed give the same assignment. Pure numpy, so the split does not
depend on a third-party package version.
"""
from __future__ import annotations

import numpy as np


def iterative_split(y: np.ndarray, ratios: list[float], seed: int) -> np.ndarray:
    """Assign each row of the 0/1 matrix ``y`` (n x q) to a subset 0..k-1 with the given ratios.

    At each step the label with the fewest remaining positives is distributed first, each of its rows
    going to the subset that still needs that label most (ties: the subset that needs the most rows,
    then random). Rows without any positive go to the subset that needs the most rows.
    """
    y = np.asarray(y, dtype=bool)
    n, q = y.shape
    ratios = np.asarray(ratios, dtype=float)
    if not np.isclose(ratios.sum(), 1.0):
        raise ValueError(f"ratios must sum to 1, got {ratios.sum()}")
    rng = np.random.default_rng(seed)
    need_rows = ratios * n
    need_label = np.outer(ratios, y.sum(axis=0))          # k x q
    assigned = np.full(n, -1, dtype=int)
    remaining = y.copy()

    def pick(candidates: np.ndarray) -> int:
        return int(candidates[rng.integers(len(candidates))]) if len(candidates) > 1 else int(candidates[0])

    while True:
        counts = remaining.sum(axis=0)
        active = np.flatnonzero(counts > 0)
        if len(active) == 0:
            break
        fewest = active[counts[active] == counts[active].min()]
        label = pick(fewest)
        rows = np.flatnonzero(remaining[:, label])
        rng.shuffle(rows)
        for row in rows:
            best = np.flatnonzero(need_label[:, label] == need_label[:, label].max())
            if len(best) > 1:
                best = best[need_rows[best] == need_rows[best].max()]
            subset = pick(best)
            assigned[row] = subset
            need_label[subset] -= y[row]
            need_rows[subset] -= 1
            remaining[row] = False
    for row in rng.permutation(np.flatnonzero(assigned < 0)):
        best = np.flatnonzero(need_rows == need_rows.max())
        subset = pick(best)
        assigned[row] = subset
        need_rows[subset] -= 1
    return assigned
