"""AC80: 3D figures carry a scale bar, a north arrow, mine-grid axis titles and a grade ramp."""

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
