"""AC80: 3D figures carry a scale bar, a north arrow, mine-grid axis titles and a grade ramp."""

import math
from itertools import pairwise

import numpy as np
import pytest
import pyvista as pv

from porphyry_geomodel.infrastructure.viz.cartography import (
    AXIS_TITLES,
    annotate_3d,
    cu_class_labels,
    cu_class_of,
    cu_log_class_edges,
    nice_length,
)


@pytest.mark.parametrize(
    ("extent", "expected"),
    [(1000.0, 200.0), (1400.0, 200.0), (2600.0, 500.0), (90.0, 10.0), (480.0, 50.0)],
)
def test_the_scale_bar_length_is_a_round_number_near_a_fifth_of_the_extent(
    extent: float, expected: float
) -> None:
    assert nice_length(extent) == expected


def test_log_classes_double_from_the_floor_and_cover_the_data() -> None:
    cu = np.array([0.0, 0.02, 0.07, 0.31, 0.9, 1.7, np.nan])
    edges = cu_log_class_edges(cu)
    assert edges[0] == 0.0
    assert edges[1] == 0.05
    assert all(b == pytest.approx(2 * a) for a, b in pairwise(edges[1:-1]))
    assert edges[-2] >= 1.7 / 2  # the top class holds the maximum
    cls = cu_class_of(cu, edges)
    assert np.isnan(cls[-1])
    assert cls[0] == 0  # below the floor
    assert cls[1] == 0
    assert cls[5] == len(edges) - 2  # the maximum sits in the top class
    labels = cu_class_labels(edges)
    assert len(labels) == len(edges) - 1
    assert labels[0].startswith("<")
    assert labels[-1].startswith(">=")


def test_annotate_adds_a_scale_bar_a_north_arrow_and_mine_grid_axes() -> None:
    plotter = pv.Plotter(off_screen=True)
    bounds = (9000.0, 10000.0, 19000.0, 20000.0, 700.0, 1100.0)
    result = annotate_3d(plotter, bounds)
    names = set(plotter.renderer.actors)
    assert {"scale_bar", "north_arrow"} <= names
    assert result.scale_bar_m == 200.0
    assert AXIS_TITLES == ("X (mine grid, m)", "Y (mine grid, m)", "RL (m)")
    assert result.axis_titles == AXIS_TITLES
    plotter.close()


def test_a_vertical_exaggeration_keeps_the_rl_ticks_true() -> None:
    plotter = pv.Plotter(off_screen=True)
    scaled = (9000.0, 10000.0, 19000.0, 20000.0, 2100.0, 3300.0)  # RL 700-1100 drawn 3x
    result = annotate_3d(plotter, scaled, z_scale=3.0)
    assert result.rl_range == (700.0, 1100.0)
    plotter.close()


def _parallel_plotter(
    position: tuple[float, float, float], up: tuple[float, float, float], scale: float
) -> pv.Plotter:
    plotter = pv.Plotter(off_screen=True, window_size=[1000, 800])
    plotter.camera.position = position
    plotter.camera.focal_point = (0.0, 0.0, 0.0)
    plotter.camera.up = up
    plotter.camera.parallel_projection = True
    plotter.camera.parallel_scale = scale
    return plotter


def test_a_plan_view_has_no_foreshortening_in_x_and_y_and_all_in_z() -> None:
    """AC101b: known values. Looking straight down the image plane is the E-N plane."""
    plotter = _parallel_plotter((0.0, 0.0, 5000.0), (0.0, 1.0, 0.0), 500.0)
    result = annotate_3d(plotter, (-400.0, 400.0, -400.0, 400.0, -100.0, 100.0), parallel=True)
    assert result.foreshortening == pytest.approx((1.0, 1.0, 0.0), abs=1e-9)
    plotter.close()


def test_an_isometric_view_foreshortens_each_axis_by_the_same_factor() -> None:
    plotter = _parallel_plotter((3000.0, 3000.0, 3000.0), (0.0, 0.0, 1.0), 500.0)
    result = annotate_3d(plotter, (-400.0, 400.0, -400.0, 400.0, -100.0, 100.0), parallel=True)
    assert result.foreshortening == pytest.approx((math.sqrt(2 / 3),) * 3, abs=1e-9)
    plotter.close()


def test_vertical_exaggeration_scales_the_rl_foreshortening() -> None:
    plotter = _parallel_plotter((0.0, -5000.0, 0.0), (0.0, 0.0, 1.0), 500.0)  # section view
    result = annotate_3d(
        plotter, (-400.0, 400.0, -400.0, 400.0, -300.0, 300.0), z_scale=3.0, parallel=True
    )
    assert result.foreshortening == pytest.approx((1.0, 0.0, 3.0), abs=1e-9)
    plotter.close()


def test_the_parallel_scale_bar_lies_in_the_image_plane_and_has_its_true_length() -> None:
    """AC101a: one metre on the bar is ``1 / metres_per_pixel`` pixels, whatever the view."""
    plotter = _parallel_plotter((3000.0, 3000.0, 3000.0), (0.0, 0.0, 1.0), 500.0)
    result = annotate_3d(plotter, (-400.0, 400.0, -400.0, 400.0, -100.0, 100.0), parallel=True)
    # window 1000 x 800: the image is 2 * 500 m high, so 1.25 m per pixel; 1333 m wide
    assert result.metres_per_pixel == pytest.approx(1.25)
    assert result.scale_bar_m == nice_length(2 * 500.0 * 1000 / 800, 0.2)  # 1250 m wide, a fifth
    points = np.asarray(
        plotter.renderer.actors["scale_bar"].GetMapper().GetInput().GetPoints().GetData()
    )
    bar = points[1] - points[0]
    assert np.linalg.norm(bar) == pytest.approx(result.scale_bar_m)
    direction = np.asarray(plotter.camera.focal_point) - np.asarray(plotter.camera.position)
    direction /= np.linalg.norm(direction)
    assert abs(float(bar @ direction)) < 1e-6 * result.scale_bar_m  # perpendicular to the view
    plotter.close()


def test_a_perspective_camera_cannot_get_an_image_plane_bar() -> None:
    plotter = pv.Plotter(off_screen=True)
    with pytest.raises(ValueError, match="parallel"):
        annotate_3d(plotter, (0.0, 1.0, 0.0, 1.0, 0.0, 1.0), parallel=True)
    plotter.close()
