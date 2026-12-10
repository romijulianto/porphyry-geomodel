"""BlockModelDefinition geometry and elevation outlier residuals."""

import numpy as np
import pytest

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.geometry import plane_fit_residuals


def test_block_model_geometry() -> None:
    bm = BlockModelDefinition(x0=0, y0=0, z0=100, dx=10, dy=20, dz=5, nx=4, ny=3, nz=2)
    assert bm.n_blocks == 24
    assert bm.block_volume == 1000.0
    cen = bm.centroids()
    assert cen.shape == (24, 3)
    assert np.allclose(cen[0], [5.0, 10.0, 102.5])
    assert bm.extent() == ((0.0, 40.0), (0.0, 60.0), (100.0, 110.0))
    assert bm.index_of(5.0, 10.0, 102.5) == 0
    assert bm.index_of(-1.0, 0.0, 100.0) is None
    assert bm.index_of(*cen[17]) == 17


def test_block_model_rejects_non_positive_dimensions() -> None:
    with pytest.raises(ValueError, match="positive"):
        BlockModelDefinition(0, 0, 0, 0, 1, 1, 1, 1, 1)


def test_plane_fit_residuals_flag_only_the_outlier() -> None:
    rng = np.random.default_rng(1)
    xy = rng.uniform(0, 800, size=(60, 2))
    z = 1400 + 0.05 * xy[:, 0] - 0.03 * xy[:, 1]
    z[7] += 80.0
    res = plane_fit_residuals(xy, z, k=10)
    assert abs(res[7]) > 70.0
    assert np.max(np.abs(np.delete(res, 7))) < 5.0
