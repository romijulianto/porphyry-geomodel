"""Cell declustering and weighted statistics."""

import numpy as np
import pytest

from porphyry_geomodel.domain.declustering import cell_weights, decluster, weighted_mean
from porphyry_geomodel.domain.statistics import summarise, weighted_correlation, weighted_quantile


def clustered_points() -> tuple[np.ndarray, np.ndarray]:
    """A regular sparse grid of low values plus a dense cluster of high values."""
    gx, gy = np.meshgrid(np.arange(0, 500, 100.0), np.arange(0, 500, 100.0))
    sparse = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(25)])
    rng = np.random.default_rng(0)
    cluster = np.column_stack(
        [rng.uniform(200, 220, 100), rng.uniform(200, 220, 100), np.zeros(100)]
    )
    xyz = np.vstack([sparse, cluster])
    values = np.r_[np.full(25, 1.0), np.full(100, 5.0)]
    return xyz, values


def test_weights_sum_to_n_and_downweight_the_cluster() -> None:
    xyz, values = clustered_points()
    w = cell_weights(xyz, 50.0)
    assert w.sum() == pytest.approx(len(xyz))
    assert w[25:].mean() < w[:25].mean()
    assert weighted_mean(values, w) < values.mean()


def test_decluster_picks_the_size_with_the_lowest_mean() -> None:
    xyz, values = clustered_points()
    res = decluster(xyz, values, (10.0, 50.0, 100.0))
    assert res.declustered_mean == min(res.means)
    assert res.declustered_mean < res.naive_mean
    assert res.weights.sum() == pytest.approx(len(xyz))
    assert res.cell_size_m == res.sizes[int(np.argmin(res.means))]


def test_regular_sampling_gets_equal_weights_and_degenerate_inputs_are_safe() -> None:
    gx, gy = np.meshgrid(np.arange(0, 400, 100.0), np.arange(0, 400, 100.0))
    xyz = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(16)])
    w = cell_weights(xyz, 60.0)
    assert np.allclose(w, 1.0)
    one = decluster(xyz[:1], np.array([2.0]), (10.0,))
    assert one.declustered_mean == 2.0
    assert cell_weights(np.zeros((0, 3)), 10.0).size == 0
    with pytest.raises(ValueError, match="cell size"):
        decluster(xyz, np.ones(16), ())


def test_weighted_statistics() -> None:
    v = np.array([1.0, 2.0, 3.0, 4.0, 100.0])
    s = summarise(v)
    assert s.n == 5
    assert s.mean == pytest.approx(22.0)
    assert s.median == pytest.approx(3.0)
    sw = summarise(v, np.array([1.0, 1.0, 1.0, 1.0, 0.0001]))
    assert sw.mean < 4.0
    assert np.isnan(summarise(np.array([np.nan])).mean)
    assert weighted_quantile(np.array([1.0, 2.0, 3.0]), np.ones(3), 0.5) == pytest.approx(2.0)
    a = np.arange(10.0)
    assert weighted_correlation(a, 2 * a + 1) == pytest.approx(1.0)
    assert weighted_correlation(a, -a) == pytest.approx(-1.0)
    assert np.isnan(weighted_correlation(a, np.ones(10)))
    assert np.isnan(weighted_correlation(a[:2], a[:2]))
