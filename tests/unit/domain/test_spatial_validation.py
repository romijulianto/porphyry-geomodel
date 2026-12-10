"""AC44: success-rate curve, blocked spatial folds with a buffer, logistic evidence weights."""

import numpy as np
import pytest

from porphyry_geomodel.domain.spatial_validation import (
    blocked_folds,
    fit_logistic,
    predict_logistic,
    success_rate_curve,
)


def test_a_perfect_ranking_captures_everything_in_the_top_cells() -> None:
    labels = np.array([True] * 10 + [False] * 90)
    scores = np.linspace(1.0, 0.0, 100)
    area, captured = success_rate_curve(scores, labels)
    assert area[0] == 0.0
    assert captured[0] == 0.0
    assert area[-1] == 1.0
    assert captured[-1] == 1.0
    assert np.interp(0.10, area, captured) == pytest.approx(1.0)
    assert np.all(np.diff(captured) >= -1e-12)


def test_a_random_ranking_follows_the_diagonal() -> None:
    rng = np.random.default_rng(1)
    labels = rng.random(20_000) < 0.2
    area, captured = success_rate_curve(rng.random(20_000), labels)
    assert np.max(np.abs(captured - area)) < 0.03


def test_success_rate_curve_needs_both_classes() -> None:
    with pytest.raises(ValueError, match="positive"):
        success_rate_curve(np.arange(5.0), np.zeros(5, dtype=bool))


def _grid_points() -> tuple[np.ndarray, np.ndarray]:
    xs, ys = np.meshgrid(np.arange(0.0, 1000.0, 25.0), np.arange(0.0, 1000.0, 25.0))
    return xs.ravel(), ys.ravel()


def test_blocked_folds_partition_the_points_into_disjoint_test_sets() -> None:
    x, y = _grid_points()
    folds = blocked_folds(x, y, block_m=250.0, n_folds=4, seed=1, buffer_blocks=0)
    assert len(folds) == 4
    tests = np.concatenate([t for _, t in folds])
    assert sorted(tests) == list(range(len(x)))  # every point is tested exactly once
    for train, test in folds:
        assert set(train).isdisjoint(test)
        assert len(train) + len(test) == len(x)


def test_a_test_block_is_a_whole_square_never_a_scatter_of_cells() -> None:
    x, y = _grid_points()
    folds = blocked_folds(x, y, block_m=250.0, n_folds=4, seed=2, buffer_blocks=0)
    block = (np.floor(x / 250.0) * 10 + np.floor(y / 250.0)).astype(int)
    for _, test in folds:
        for b in set(block[test]):
            assert (block == b).sum() == (block[test] == b).sum()  # the block is not split


def test_buffer_removes_the_neighbouring_blocks_from_training() -> None:
    x, y = _grid_points()
    (train, test), *_ = blocked_folds(x, y, block_m=250.0, n_folds=4, seed=3, buffer_blocks=1)
    bx, by = np.floor(x / 250.0).astype(int), np.floor(y / 250.0).astype(int)
    for i in train[::7]:
        for j in test[::5]:
            assert max(abs(bx[i] - bx[j]), abs(by[i] - by[j])) > 1
    no_buffer, _ = blocked_folds(x, y, 250.0, 4, 3, 0)[0]
    assert len(train) < len(no_buffer)


def test_folds_are_reproducible_for_a_seed_and_differ_between_seeds() -> None:
    x, y = _grid_points()
    a = blocked_folds(x, y, 250.0, 4, 5, 0)
    b = blocked_folds(x, y, 250.0, 4, 5, 0)
    c = blocked_folds(x, y, 250.0, 4, 6, 0)
    assert all(np.array_equal(p[1], q[1]) for p, q in zip(a, b, strict=True))
    assert not all(np.array_equal(p[1], q[1]) for p, q in zip(a, c, strict=True))


def test_logistic_regression_recovers_a_known_relationship() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=(4000, 2))
    p = 1.0 / (1.0 + np.exp(-(0.5 + 2.0 * x[:, 0] - 1.0 * x[:, 1])))
    y = rng.random(4000) < p
    coef = fit_logistic(x, y)
    assert coef[0] == pytest.approx(0.5, abs=0.2)
    assert coef[1] == pytest.approx(2.0, abs=0.3)
    assert coef[2] == pytest.approx(-1.0, abs=0.3)
    prob = predict_logistic(coef, x)
    assert np.all((prob > 0) & (prob < 1))


def test_logistic_regression_is_stable_for_separable_data() -> None:
    x = np.concatenate([np.zeros(50), np.ones(50)])[:, None]
    y = np.concatenate([np.zeros(50), np.ones(50)]).astype(bool)
    coef = fit_logistic(x, y)
    assert np.all(np.isfinite(coef))  # the ridge penalty keeps the coefficients finite
    assert coef[1] > 0


def test_spread_deals_the_blocks_of_a_compact_target_to_different_folds() -> None:
    x, y = _grid_points()
    target = np.hypot(x - 500.0, y - 500.0) < 150.0  # a compact cluster over several blocks
    spread = blocked_folds(x, y, 100.0, 4, 11, 0, spread=target)
    assert all(target[t].any() for _, t in spread)  # every fold tests part of the target
    assert sorted(np.concatenate([t for _, t in spread])) == list(range(len(x)))
    assert len(spread) == 4
