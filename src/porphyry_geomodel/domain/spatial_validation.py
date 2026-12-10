"""Validation of a prospectivity model: success-rate curve, blocked spatial folds, logistic fit.

Neighbouring cells are strongly correlated, so a random split of cells overstates skill: a test
cell has a near-identical neighbour in the training set. Blocked folds hold out whole squares,
and a buffer of blocks around each test block can be removed from training as well.
"""

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]
IntArray = NDArray[np.int64]


def success_rate_curve(
    scores: ArrayLike, labels: ArrayLike, n_points: int = 101
) -> tuple[Array, Array]:
    """Share of the positive cells captured against the share of the area ranked highest.

    Cells are ranked by decreasing score (ties share the average, so a constant score gives the
    diagonal). Returns ``(area_fraction, captured_fraction)`` from ``(0, 0)`` to ``(1, 1)``.
    """
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=bool)
    if not y.any() or y.all():
        raise ValueError("success-rate curve needs at least one positive and one negative cell")
    order = np.argsort(-s, kind="mergesort")
    s_sorted, y_sorted = s[order], y[order]
    # ties: a run of equal scores is ranked as a block and contributes proportionally
    cum_area = np.arange(1, len(s) + 1) / len(s)
    cum_pos = np.cumsum(y_sorted) / y.sum()
    ends = np.r_[np.nonzero(np.diff(s_sorted))[0], len(s) - 1]
    area = np.r_[0.0, cum_area[ends]]
    captured = np.r_[0.0, cum_pos[ends]]
    grid = np.linspace(0.0, 1.0, n_points)
    return grid, np.interp(grid, area, captured)


def blocked_folds(
    easting: ArrayLike,
    northing: ArrayLike,
    block_m: float,
    n_folds: int,
    seed: int,
    buffer_blocks: int = 0,
    spread: ArrayLike | None = None,
) -> list[tuple[IntArray, IntArray]]:
    """``n_folds`` pairs ``(train_index, test_index)`` from square blocks of ``block_m``.

    Blocks are assigned to folds at random (seeded). Every point is tested exactly once. Training
    excludes the blocks within ``buffer_blocks`` (Chebyshev distance) of any test block.

    ``spread`` is an optional boolean mask of points (for example the rare positive cells): the
    blocks that contain such points are dealt to the folds in turn before the other blocks, so a
    compact target does not end up in a single fold.
    """
    if block_m <= 0 or n_folds < 2:
        raise ValueError("block size must be positive and at least two folds are needed")
    bx = np.floor(np.asarray(easting, dtype=float) / block_m).astype(np.int64)
    by = np.floor(np.asarray(northing, dtype=float) / block_m).astype(np.int64)
    keys = bx - bx.min() + (by - by.min()) * (int(bx.max() - bx.min()) + 1 + 2 * buffer_blocks)
    blocks = np.unique(keys)
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(blocks))
    if spread is not None:
        marked = set(np.unique(keys[np.asarray(spread, dtype=bool)]).tolist())
        order = np.array(
            [b for b in order if int(blocks[b]) in marked]
            + [b for b in order if int(blocks[b]) not in marked],
            dtype=np.int64,
        )
        n_marked = len(marked)
        fold_of_block = {
            int(blocks[b]): int(rank % n_folds) for rank, b in enumerate(order[:n_marked])
        }
        fold_of_block.update(
            {int(blocks[b]): int(rank % n_folds) for rank, b in enumerate(order[n_marked:])}
        )
    else:
        fold_of_block = {int(blocks[b]): int(rank % n_folds) for rank, b in enumerate(order)}
    fold = np.array([fold_of_block[int(k)] for k in keys])
    folds: list[tuple[IntArray, IntArray]] = []
    for f in range(n_folds):
        test = np.nonzero(fold == f)[0]
        near = np.zeros(len(keys), dtype=bool)
        for i in np.unique(keys[test]):
            sel = keys == i
            cx, cy = int(bx[sel][0]), int(by[sel][0])
            near |= (np.abs(bx - cx) <= buffer_blocks) & (np.abs(by - cy) <= buffer_blocks)
        train = np.nonzero(~near & (fold != f))[0]
        folds.append((train.astype(np.int64), test.astype(np.int64)))
    return folds


def fit_logistic(features: Array, labels: ArrayLike, ridge: float = 1e-2, iters: int = 50) -> Array:
    """Ridge-penalised logistic regression by Newton steps; returns ``[intercept, *weights]``.

    The small ridge keeps the coefficients finite when the classes are separable. The intercept
    is not penalised.
    """
    x = np.column_stack([np.ones(len(features)), np.asarray(features, dtype=float)])
    y = np.asarray(labels, dtype=float)
    beta = np.zeros(x.shape[1])
    penalty = ridge * np.eye(x.shape[1])
    penalty[0, 0] = 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(x @ beta, -30.0, 30.0)))
        gradient = x.T @ (p - y) + penalty @ beta
        hessian = (x * (p * (1.0 - p))[:, None]).T @ x + penalty + 1e-9 * np.eye(x.shape[1])
        step = np.linalg.solve(hessian, gradient)
        beta = beta - step
        if float(np.max(np.abs(step))) < 1e-8:
            break
    return beta


def predict_logistic(coefficients: Array, features: Array) -> Array:
    """Probability for each row of ``features`` under ``fit_logistic`` coefficients."""
    x = np.column_stack([np.ones(len(features)), np.asarray(features, dtype=float)])
    return np.asarray(1.0 / (1.0 + np.exp(-np.clip(x @ coefficients, -30.0, 30.0))), dtype=float)
