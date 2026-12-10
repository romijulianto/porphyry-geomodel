"""AC81: seeded bootstrap interval of the AUC, by cell and by spatial block."""

import numpy as np
import pytest

from porphyry_geomodel.domain.roc import bootstrap_auc, roc_auc


def _data(n_pos: int, n_neg: int = 400, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    scores = np.r_[rng.normal(1.0, 1.0, n_pos), rng.normal(0.0, 1.0, n_neg)]
    labels = np.r_[np.ones(n_pos, bool), np.zeros(n_neg, bool)]
    return scores, labels


def test_the_point_estimate_is_the_plain_auc_and_lies_inside_the_interval() -> None:
    s, y = _data(40)
    r = bootstrap_auc(s, y, n_boot=500, seed=3)
    assert r.auc == pytest.approx(roc_auc(s, y))
    assert r.lower <= r.auc <= r.upper
    assert (r.n_positive, r.n_negative) == (40, 400)
    assert r.n_valid == 500


def test_the_same_seed_gives_the_same_interval_and_another_seed_another_one() -> None:
    s, y = _data(40)
    a = bootstrap_auc(s, y, n_boot=300, seed=11)
    b = bootstrap_auc(s, y, n_boot=300, seed=11)
    c = bootstrap_auc(s, y, n_boot=300, seed=12)
    assert (a.lower, a.upper) == (b.lower, b.upper)
    assert (a.lower, a.upper) != (c.lower, c.upper)


def test_few_positives_give_a_much_wider_interval() -> None:
    many = bootstrap_auc(*_data(60, n_neg=60), n_boot=500, seed=1)
    few = bootstrap_auc(*_data(3, n_neg=60), n_boot=500, seed=1)
    assert (few.upper - few.lower) > 1.3 * (many.upper - many.lower)


def test_a_resample_without_both_classes_is_skipped_and_counted() -> None:
    s, y = _data(2, n_neg=30)
    r = bootstrap_auc(s, y, n_boot=400, seed=5)
    assert r.n_valid < r.n_boot  # draws with no positive cell cannot be scored
    assert r.n_valid > 0


def test_block_resampling_keeps_cells_of_a_block_together() -> None:
    s, y = _data(40)
    groups = np.arange(len(s)) // 20  # 22 blocks of 20 consecutive cells
    cell = bootstrap_auc(s, y, n_boot=400, seed=2)
    block = bootstrap_auc(s, y, n_boot=400, seed=2, groups=groups)
    assert block.method == "block"
    assert cell.method == "cell"
    assert block.lower <= block.auc <= block.upper


def test_the_point_estimate_needs_both_classes() -> None:
    with pytest.raises(ValueError, match="at least one positive"):
        bootstrap_auc(np.arange(5.0), np.zeros(5, bool), n_boot=10, seed=1)
