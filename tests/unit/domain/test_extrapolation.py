"""Distance below the data and depth bands (spec 004 AC69)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.extrapolation import depth_band, depth_below_data


def test_depth_below_the_deepest_sample_within_the_footprint() -> None:
    # two holes: a deep one at x = 0 (to z = 100) and a short one at x = 300 (to z = 400)
    samples = np.array([[0.0, 0.0, z] for z in range(100, 500, 20)] + [[300.0, 0.0, 400.0]])
    blocks = np.array(
        [
            [0.0, 0.0, 50.0],  # 50 m below the deep hole
            [0.0, 0.0, 300.0],  # inside the drilled interval
            [300.0, 0.0, 350.0],  # 50 m below the short hole, the deep one is 300 m away
            [900.0, 0.0, 0.0],  # nothing within the footprint
        ]
    )
    got = depth_below_data(blocks, samples, footprint_m=150.0)
    assert got[:3] == pytest.approx([50.0, 0.0, 50.0])
    assert np.isnan(got[3])
    # a wider footprint lets the deep hole vouch for the block below the short one
    assert depth_below_data(blocks[2:3], samples, footprint_m=400.0)[0] == 0.0


def test_depth_bands_are_labelled_by_elevation() -> None:
    labels = depth_band(np.array([1405.0, 1399.9, 1200.0, 1150.0]), 100.0)
    assert labels.tolist() == ["RL 1400-1500", "RL 1300-1400", "RL 1200-1300", "RL 1100-1200"]


def test_block_indices_of_points_are_vectorised_and_minus_one_outside() -> None:
    from porphyry_geomodel.domain.block_model import BlockModelDefinition

    d = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 3, 2, 2)
    pts = np.array([[5.0, 5.0, 5.0], [25.0, 15.0, 15.0], [35.0, 0.0, 0.0]])
    got = d.indices_of(pts)
    assert got.tolist() == [d.index_of(5, 5, 5), d.index_of(25, 15, 15), -1]
