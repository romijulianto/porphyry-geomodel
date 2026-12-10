"""Parent cells over a sub-block grid, kriging-neighbourhood metrics and class smoothing."""

import numpy as np
import pytest

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.kriging import (
    block_variance,
    discretisation_offsets,
    krige_batch,
    kriging_efficiency,
    simple_kriging_mean_weight,
)
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.variography import Structure, VariogramModel

SUB = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 7, 4, 2)


def test_parent_grid_groups_whole_sub_blocks_and_pads_the_last_row() -> None:
    grid = ParentGrid.of_size(SUB, (30.0, 20.0, 10.0))
    assert grid.factor == (3, 2, 1)
    assert grid.shape == (3, 2, 2)  # ceil(7 / 3), 4 / 2, 2 / 1
    parent = grid.parent_index()
    assert parent.shape == (SUB.n_blocks,)
    assert parent[0] == parent[1] == parent[2]  # first three sub-blocks along x
    assert parent[3] != parent[2]
    cen = grid.centroids()
    assert cen[parent[0]].tolist() == [15.0, 10.0, 5.0]
    # every sub-block centroid lies inside its parent cell
    sub = SUB.centroids()
    assert np.all(np.abs(sub - cen[parent]) <= np.array(grid.size) / 2 + 1e-9)


def test_parent_size_must_be_a_multiple_of_the_sub_block() -> None:
    with pytest.raises(ValueError, match="multiple"):
        ParentGrid.of_size(SUB, (25.0, 20.0, 10.0))


MODEL = VariogramModel(0.1, (Structure("spherical", 0.9, (100.0, 100.0, 100.0)),), 0.0)


def test_simple_kriging_gives_the_mean_more_weight_far_from_the_data() -> None:
    offsets = discretisation_offsets((10.0, 10.0, 10.0), (2, 2, 2))
    samples = np.array([[[0.0, 0.0, 0.0], [20.0, 0.0, 0.0], [0.0, 20.0, 0.0]]])
    valid = np.ones((1, 3), dtype=bool)
    near = simple_kriging_mean_weight(MODEL, np.array([[5.0, 5.0, 0.0]]), samples, valid, offsets)
    far = simple_kriging_mean_weight(MODEL, np.array([[90.0, 90.0, 0.0]]), samples, valid, offsets)
    assert 0.0 <= near[0] < far[0] <= 1.0
    # beyond the range the data carry no weight: the mean takes it all
    beyond = simple_kriging_mean_weight(
        MODEL, np.array([[500.0, 0.0, 0.0]]), samples, valid, offsets
    )
    assert beyond[0] == pytest.approx(1.0)


def test_kriging_efficiency_is_one_minus_the_variance_ratio() -> None:
    offsets = discretisation_offsets((10.0, 10.0, 10.0), (2, 2, 2))
    bvar = block_variance(MODEL, offsets)
    samples = np.array([[[0.0, 0.0, 0.0], [20.0, 0.0, 0.0]]])
    batch = krige_batch(
        MODEL, np.array([[5.0, 0.0, 0.0]]), samples, np.ones((1, 2)), np.ones((1, 2), bool),
        offsets, bvar,
    )  # fmt: skip
    ke = kriging_efficiency(bvar, batch.variance)
    assert ke[0] == pytest.approx((bvar - batch.variance[0]) / bvar)
    assert 0 < ke[0] < 1


def test_class_smoothing_removes_isolated_blocks_and_keeps_unestimated_ones() -> None:
    from porphyry_geomodel.domain.resource import smooth_classes

    codes = np.full((1, 7, 7), 2.0)  # (nz, ny, nx): an Indicated bench
    codes[0, 3, 3] = 1.0  # one isolated Inferred block ("spotted dog")
    codes[0, 0, 0] = np.nan  # not estimated
    codes[0, 6, :] = 1.0  # a contiguous Inferred row stays
    out = smooth_classes(codes, radius=1, passes=1)
    assert out[0, 3, 3] == 2.0
    assert np.isnan(out[0, 0, 0])
    assert (out[0, 6, 1:-1] == 1.0).all()
