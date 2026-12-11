"""The project DTM as a gridded ground surface: sampled at nodes, bilinear between (spec 005 AC84)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.topography import TopographyGrid


def plane(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return 1400.0 + 0.1 * (x - 1000.0) - 0.05 * (y - 2000.0)


def test_sampled_grid_covers_the_extent_and_holds_the_terrain_at_its_nodes() -> None:
    grid = TopographyGrid.sample(plane, (1000.0, 1095.0, 2000.0, 2047.0), 10.0)
    assert grid.x0 <= 1000.0
    assert grid.x0 + (grid.nx - 1) * grid.dx >= 1095.0
    assert grid.y0 <= 2000.0
    assert grid.y0 + (grid.ny - 1) * grid.dy >= 2047.0
    assert grid.rl.shape == (grid.ny, grid.nx)
    xs = grid.x0 + np.arange(grid.nx) * grid.dx
    ys = grid.y0 + np.arange(grid.ny) * grid.dy
    gx, gy = np.meshgrid(xs, ys)
    np.testing.assert_allclose(grid.rl, plane(gx, gy))


def test_bilinear_interpolation_is_exact_on_a_plane_and_clamps_outside_the_grid() -> None:
    grid = TopographyGrid.sample(plane, (1000.0, 1100.0, 2000.0, 2100.0), 20.0)
    xy = np.array([[1013.0, 2031.0], [1099.9, 2000.1], [1050.0, 2050.0]])
    np.testing.assert_allclose(grid(xy), plane(xy[:, 0], xy[:, 1]), atol=1e-9)
    # outside the grid the surface keeps the value of the nearest edge (no extrapolated slope)
    edge = grid(np.array([[900.0, 2050.0], [1000.0, 2050.0]]))
    assert edge[0] == pytest.approx(edge[1])


def test_highest_point_is_the_largest_node_value() -> None:
    def dome(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 1500.0 - 0.01 * ((x - 50.0) ** 2 + (y - 50.0) ** 2)

    grid = TopographyGrid.sample(dome, (0.0, 100.0, 0.0, 100.0), 10.0)
    assert grid.max_rl == pytest.approx(1500.0)


def test_spacing_must_be_positive() -> None:
    with pytest.raises(ValueError, match="spacing"):
        TopographyGrid.sample(plane, (0.0, 10.0, 0.0, 10.0), 0.0)
