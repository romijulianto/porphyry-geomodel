"""Robust statistics, fuzzy overlay, ROC AUC, plan geometry and target extraction."""

import numpy as np
import pytest

from porphyry_geomodel.domain.fuzzy import fuzzy_gamma, linear_membership
from porphyry_geomodel.domain.plan_geometry import (
    convex_hull,
    distance_to_line,
    distance_to_segments,
    signed_distance_to_hull,
)
from porphyry_geomodel.domain.robust_stats import additive_index, robust_zscores
from porphyry_geomodel.domain.roc import roc_auc
from porphyry_geomodel.domain.targeting import extract_targets, label_regions


def test_robust_z_ignores_a_single_outlier() -> None:
    data = np.array([10, 11, 9, 10, 12, 10, 11, 9, 10, 1000.0])
    z = robust_zscores(data)
    assert abs(z[:-1]).max() < 2.5
    assert z[-1] > 10


def test_constant_data_gives_zero_scores() -> None:
    assert np.all(robust_zscores([5.0, 5.0, 5.0]) == 0.0)


def test_additive_index_is_a_clipped_weighted_mean() -> None:
    cols = {"a": np.array([1.0, 1.2, 100.0, 0.9, 1.1]), "b": np.array([1.0, 1.0, 1.0, 1.0, 1.0])}
    idx = additive_index(cols, {"a": 1.0, "b": 1.0}, z_cap=3.0)
    assert idx.shape == (5,)
    assert idx[2] == pytest.approx(1.5)  # a capped at 3, b is 0 -> (3 + 0) / 2
    with pytest.raises(ValueError, match="weights"):
        additive_index(cols, {"a": 0.0})


def test_linear_membership_increasing_and_decreasing() -> None:
    assert linear_membership([0, 5, 10], 0, 10).tolist() == [0.0, 0.5, 1.0]
    assert linear_membership([400, 200, 0], 400, 0).tolist() == [0.0, 0.5, 1.0]
    with pytest.raises(ValueError, match="differ"):
        linear_membership([1], 2, 2)


def test_fuzzy_gamma_limits() -> None:
    mu = {"a": np.array([0.2, 0.9]), "b": np.array([0.6, 0.9])}
    w = {"a": 1.0, "b": 1.0}
    and_ = fuzzy_gamma(mu, w, 0.0)
    or_ = fuzzy_gamma(mu, w, 1.0)
    assert and_[0] == pytest.approx(np.sqrt(0.2 * 0.6))
    assert or_[0] == pytest.approx(1 - np.sqrt(0.8 * 0.4))
    assert and_[0] <= fuzzy_gamma(mu, w, 0.8)[0] <= or_[0] + 1e-12
    assert and_[1] == pytest.approx(0.9)
    with pytest.raises(ValueError, match="gamma"):
        fuzzy_gamma(mu, w, 1.5)


def test_fuzzy_floor_prevents_a_veto() -> None:
    mu = {"a": np.array([0.0]), "b": np.array([1.0])}
    assert fuzzy_gamma(mu, {"a": 0.1, "b": 0.9}, 0.8)[0] > 0.0


def test_roc_auc_known_cases() -> None:
    assert roc_auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]) == pytest.approx(0.75)
    assert roc_auc([1, 2, 3, 4], [0, 0, 1, 1]) == 1.0
    assert roc_auc([4, 3, 2, 1], [0, 0, 1, 1]) == 0.0
    assert roc_auc([1, 1, 1, 1], [0, 1, 0, 1]) == 0.5  # ties count one half
    with pytest.raises(ValueError, match="positive and one negative"):
        roc_auc([1, 2], [1, 1])


def test_roc_auc_matches_pairwise_definition() -> None:
    rng = np.random.default_rng(3)
    s = np.round(rng.normal(size=60), 1)
    y = rng.random(60) < 0.4
    pos, neg = s[y], s[~y]
    expected = np.mean([(p > n) + 0.5 * (p == n) for p in pos for n in neg])
    assert roc_auc(s, y) == pytest.approx(expected)


def test_convex_hull_and_signed_distance() -> None:
    xs = np.array([0, 10, 10, 0, 5.0])
    ys = np.array([0, 0, 10, 10, 5.0])
    hull = convex_hull(xs, ys)
    assert len(hull) == 4
    d = signed_distance_to_hull(np.array([5.0, 15.0, 10.0]), np.array([5.0, 5.0, 5.0]), hull)
    assert d[0] == pytest.approx(5.0)
    assert d[1] == pytest.approx(-5.0)
    assert d[2] == pytest.approx(0.0)
    assert distance_to_segments(np.array([5.0]), np.array([-3.0]), hull)[0] == pytest.approx(3.0)


def test_distance_to_line_uses_azimuth() -> None:
    d = distance_to_line(np.array([10.0, 0.0]), np.array([0.0, 10.0]), 0.0, 0.0, 0.0)
    assert d.tolist() == pytest.approx([10.0, 0.0])  # a north-south line: east offset counts
    diag = distance_to_line(np.array([10.0]), np.array([10.0]), 0.0, 0.0, 45.0)
    assert diag[0] == pytest.approx(0.0)


def test_label_regions_four_connectivity() -> None:
    mask = np.array([[1, 1, 0, 0], [0, 0, 0, 1], [1, 0, 0, 1], [0, 1, 0, 0]], dtype=bool)
    labels = label_regions(mask)
    assert labels.max() == 4  # diagonal neighbours are separate regions
    assert labels[0, 0] == labels[0, 1] == 1


def test_extract_targets_ranks_by_integrated_score_and_filters_small() -> None:
    score = np.zeros((10, 10))
    score[1:4, 1:4] = 0.9  # 9 cells
    score[6:8, 6:9] = 0.95  # 6 cells, higher mean but smaller
    score[9, 9] = 0.99  # single cell below the area limit
    evidence = {"geochem": score.copy()}
    regions, ranked = extract_targets(score, evidence, 100.0, 0.5, 2.0, 5)  # 1 cell = 1 ha
    assert [r.n_cells for r in regions] == [9, 6]
    assert ranked[2, 2] == 1
    assert ranked[7, 7] == 2
    assert ranked[9, 9] == 0
    assert regions[0].integrated_score == pytest.approx(9 * 0.9 * 1.0)
    assert regions[0].evidence_means["geochem"] == pytest.approx(0.9)
    assert len(extract_targets(score, evidence, 100.0, 0.5, 2.0, 1)[0]) == 1
