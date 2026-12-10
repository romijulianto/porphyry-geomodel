"""Neighbourhood selection rules (max per hole, max samples, minimum samples)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.neighbourhood import rank_within_hole, select_neighbours

INF = np.inf


def test_rank_within_hole_counts_per_hole_in_distance_order() -> None:
    holes = np.array([[1, 2, 1, 1, 2, 3]])
    valid = np.ones((1, 6), bool)
    assert rank_within_hole(holes, valid)[0].tolist() == [0, 0, 1, 2, 1, 0]


def test_max_per_hole_and_max_samples_pick_the_nearest_allowed() -> None:
    holes = np.array([[1, 1, 1, 2, 2, 3]])
    dist = np.array([[5.0, 6.0, 7.0, 8.0, 9.0, 10.0]])
    hood = select_neighbours(holes, dist, min_samples=2, max_samples=4, max_per_hole=2)
    assert hood.keep[0].tolist() == [True, True, False, True, True, False]
    assert hood.n_samples[0] == 4
    assert hood.n_holes[0] == 2
    assert hood.hole_distance[0] == pytest.approx((5.0 + 8.0) / 2)


def test_blocks_below_the_minimum_are_dropped_and_padding_is_ignored() -> None:
    holes = np.array([[1, 2, 0, 0], [1, 2, 3, 4]])
    dist = np.array([[3.0, 4.0, INF, INF], [3.0, 4.0, 5.0, 6.0]])
    hood = select_neighbours(holes, dist, min_samples=3, max_samples=10, max_per_hole=5)
    assert hood.n_samples.tolist() == [0, 4]
    assert not hood.keep[0].any()
    assert np.isnan(hood.hole_distance[0])
    assert hood.n_holes.tolist() == [0, 4]
    # mean of the three nearest holes only
    assert hood.hole_distance[1] == pytest.approx((3 + 4 + 5) / 3)


def test_each_row_is_independent() -> None:
    rng = np.random.default_rng(3)
    holes = rng.integers(0, 4, size=(50, 12))
    dist = np.sort(rng.uniform(1, 100, size=(50, 12)), axis=1)
    hood = select_neighbours(holes, dist, 1, 8, 3)
    for i in range(50):
        single = select_neighbours(holes[i : i + 1], dist[i : i + 1], 1, 8, 3)
        assert (single.keep[0] == hood.keep[i]).all()
    assert hood.n_samples.max() <= 8
