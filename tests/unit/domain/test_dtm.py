"""Regular DTM grid and its decimated TIN (spec 005 B, AC89)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.dtm import decimate, sample_grid
from porphyry_geomodel.domain.topography import TopographyGrid


def _plane(x, y):
    return 1000.0 + 0.1 * x - 0.05 * y


def _bump(x, y):
    return 1000.0 + 5.0 * np.sin(x / 30.0) * np.cos(y / 25.0)


def test_grid_covers_the_extent_and_the_stride_divides_it() -> None:
    g = sample_grid(_plane, 1013.0, 2021.0, 1290.0, 2250.0, 10.0, 4)
    assert (g.nx - 1) % 4 == 0
    assert (g.ny - 1) % 4 == 0
    assert g.x0 <= 1013.0
    assert g.y0 <= 2021.0
    assert g.x0 + g.spacing_m * (g.nx - 1) >= 1290.0
    assert g.y0 + g.spacing_m * (g.ny - 1) >= 2250.0
    x, y = g.node_xy()
    assert np.allclose(g.rl, _plane(x, y))


def test_a_plane_decimates_without_error() -> None:
    g = sample_grid(_plane, 0.0, 0.0, 200.0, 160.0, 10.0, 4)
    mesh, stats = decimate(g, 4)
    assert stats.max_abs_dz_m < 1e-9
    assert stats.rms_dz_m < 1e-9
    assert stats.tin_spacing_m == 40.0
    assert stats.stride == 4
    assert stats.n_triangles == mesh.n_faces == 2 * 5 * 4
    assert stats.n_tin_vertices == 6 * 5
    assert stats.n_source_nodes == g.nx * g.ny


def test_stride_one_reproduces_the_grid() -> None:
    g = sample_grid(_bump, 0.0, 0.0, 100.0, 100.0, 10.0, 1)
    mesh, stats = decimate(g, 1)
    assert stats.max_abs_dz_m < 1e-9
    assert mesh.n_vertices == g.nx * g.ny


def test_reported_error_is_the_error_of_the_tin_at_the_source_nodes() -> None:
    """Interpolate the returned mesh independently (matplotlib) and compare with the statement."""
    from matplotlib.tri import LinearTriInterpolator, Triangulation

    g = sample_grid(_bump, 0.0, 0.0, 240.0, 200.0, 10.0, 4)
    mesh, stats = decimate(g, 4)
    tri = Triangulation(mesh.vertices[:, 0], mesh.vertices[:, 1], mesh.faces)
    interp = LinearTriInterpolator(tri, mesh.vertices[:, 2])
    x, y = g.node_xy()
    dz = np.asarray(interp(x, y)) - g.rl
    assert np.isfinite(dz).all()
    assert float(np.abs(dz).max()) == pytest.approx(stats.max_abs_dz_m, abs=1e-9)
    assert float(np.sqrt(np.mean(dz**2))) == pytest.approx(stats.rms_dz_m, abs=1e-9)
    assert stats.max_abs_dz_m > 0.01  # a bump is not exactly representable


def test_the_better_diagonal_never_does_worse_than_a_fixed_one() -> None:
    g = sample_grid(_bump, 0.0, 0.0, 240.0, 200.0, 10.0, 4)
    _, stats = decimate(g, 4)
    # a saddle ridge along one diagonal: the slash diagonal is exact, the other is not
    ridge = TopographyGrid(
        0.0, 0.0, 10.0, 10.0, np.fromfunction(lambda j, i: 100.0 + 3.0 * np.minimum(i, j), (9, 9))
    )
    _, ridge_stats = decimate(ridge, 4)
    assert ridge_stats.max_abs_dz_m < 1e-9
    assert stats.n_triangles > 0


def test_a_grid_the_stride_does_not_divide_is_refused() -> None:
    with pytest.raises(ValueError, match="multiple"):
        decimate(TopographyGrid(0.0, 0.0, 10.0, 10.0, np.zeros((7, 7))), 4)


def test_the_exported_grid_is_the_model_topography_on_the_same_lattice() -> None:
    """Integration of workstreams A and B: one grid class and one lattice for the DTM.

    The geological model samples its ground surface with ``TopographyGrid.sample`` over the model
    extent; the mine-grid export samples a larger extent for the TIN. Both are ``TopographyGrid``
    and share the nodes, so the exported DTM is the model's ground where they overlap.
    """
    export = sample_grid(_bump, 1013.0, 2021.0, 1690.0, 2650.0, 10.0, 4)
    model = TopographyGrid.sample(_bump, (1105.0, 1490.0, 2133.0, 2480.0), 10.0)
    assert isinstance(export, TopographyGrid)
    i0 = round((model.x0 - export.x0) / export.dx)
    j0 = round((model.y0 - export.y0) / export.dy)
    assert export.x0 + i0 * export.dx == model.x0
    assert export.y0 + j0 * export.dy == model.y0
    shared = export.rl[j0 : j0 + model.ny, i0 : i0 + model.nx]
    assert np.array_equal(shared, model.rl)
    rng = np.random.default_rng(5)
    xy = np.column_stack([rng.uniform(1105.0, 1490.0, 300), rng.uniform(2133.0, 2480.0, 300)])
    assert np.allclose(export(xy), model(xy), atol=1e-9)


def test_node_xy_of_a_topography_grid() -> None:
    g = TopographyGrid(100.0, 200.0, 10.0, 10.0, np.zeros((3, 4)))
    x, y = g.node_xy()
    assert x.shape == y.shape == (3, 4)
    assert x[0].tolist() == [100.0, 110.0, 120.0, 130.0]
    assert y[:, 0].tolist() == [200.0, 210.0, 220.0]
    assert g.spacing_m == 10.0
    with pytest.raises(ValueError, match="square"):
        _ = TopographyGrid(0.0, 0.0, 10.0, 5.0, np.zeros((2, 2))).spacing_m
