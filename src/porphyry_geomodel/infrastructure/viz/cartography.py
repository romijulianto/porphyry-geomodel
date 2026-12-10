"""Cartographic furniture for the 3D figures: axis titles, scale bar, north arrow, grade classes.

A 3D view has no single map scale, so the figures carry what can be stated honestly: axes with
mine-grid titles and true tick values (the RL ticks are true even where the vertical axis is
exaggerated), a scale bar laid along the mine-grid X axis in the scene, and an arrow along mine-grid
north (+Y). The mine grid is rotated from UTM (see ``docs/geodesy.md``), so the arrow says "mine
grid". Drillhole grade is drawn in doubling log classes with the class limits on the colour bar
instead of a continuous ramp clipped at one value (AC80).
"""

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import pyvista as pv
from numpy.typing import NDArray

AXIS_TITLES = ("X (mine grid, m)", "Y (mine grid, m)", "RL (m)")
#: Floor of the log grade classes (Cu %): below it the grade is background.
CU_CLASS_FLOOR = 0.05
MAX_CU_CLASSES = 8


@dataclass(frozen=True)
class Cartography:
    """What ``annotate_3d`` drew."""

    scale_bar_m: float
    axis_titles: tuple[str, str, str]
    rl_range: tuple[float, float]


def nice_length(extent_m: float, fraction: float = 0.2) -> float:
    """The largest 1, 2 or 5 times a power of ten that does not exceed ``fraction`` of ``extent_m``."""
    target = max(extent_m * fraction, 1e-9)
    power = 10.0 ** math.floor(math.log10(target))
    return max(m * power for m in (1.0, 2.0, 5.0, 10.0) if m * power <= target + 1e-9)


def annotate_3d(
    plotter: pv.Plotter,
    bounds: tuple[float, float, float, float, float, float],
    *,
    z_scale: float = 1.0,
    camera_position: tuple[float, float, float] | None = None,
) -> Cartography:
    """Add titled axes, a scale bar and a north arrow to a scene drawn inside ``bounds``.

    ``bounds`` are those of the drawn (scaled) geometry; ``z_scale`` is the vertical exaggeration
    applied to it, so the RL tick labels show true values. The scale bar and the arrow are put at
    the base corner nearest to ``camera_position`` (default: the south-west corner), outside the
    box, so that they sit in front of the model instead of behind it.
    """
    x0, x1, y0, y1, z0, z1 = bounds
    rl = (z0 / z_scale, z1 / z_scale)
    plotter.show_bounds(
        bounds=bounds,
        axes_ranges=(x0, x1, y0, y1, rl[0], rl[1]),
        xtitle=AXIS_TITLES[0],
        ytitle=AXIS_TITLES[1],
        ztitle=AXIS_TITLES[2],
        grid="back",
        location="outer",
        ticks="outside",
        font_size=12,
        color="black",
        n_xlabels=4,
        n_ylabels=4,
        n_zlabels=4,
        fmt="%.0f",
    )
    dx, dy = x1 - x0, y1 - y0
    length = nice_length(dx)
    cam = camera_position or (x0, y0, z1)
    near_x = x0 if abs(cam[0] - x0) <= abs(cam[0] - x1) else x1
    near_y = y0 if abs(cam[1] - y0) <= abs(cam[1] - y1) else y1
    out_x = -1.0 if near_x == x0 else 1.0
    out_y = -1.0 if near_y == y0 else 1.0
    # scale bar along X on the near front edge, just outside the box
    y_bar = near_y + out_y * 0.07 * dy
    xa = near_x
    xb = near_x - out_x * length
    pa, pb = np.array([xa, y_bar, z0]), np.array([xb, y_bar, z0])
    tick = 0.015 * (z1 - z0 + dx)
    bar = pv.PolyData()
    bar.points = np.array(
        [
            pa,
            pb,
            pa + np.array([0, 0, tick]),
            pa - np.array([0, 0, tick]),
            pb + np.array([0, 0, tick]),
            pb - np.array([0, 0, tick]),
        ]
    )
    bar.lines = np.array([2, 0, 1, 2, 2, 3, 2, 4, 5])
    plotter.add_mesh(bar, color="black", line_width=7, name="scale_bar", lighting=False)
    plotter.add_point_labels(
        np.array([(pa + pb) / 2 + np.array([0.0, out_y * 0.05 * dy, -4.0 * tick])]),
        [f"{length:g} m (along X)"],
        font_size=15,
        text_color="black",
        shape=None,
        show_points=False,
        always_visible=True,
        name="scale_bar_label",
    )
    # north arrow: mine-grid +Y, beside the near x edge
    arrow_len = 0.25 * dy
    start = np.array([near_x + out_x * 0.12 * dx, y0, z0 - 0.04 * (z1 - z0)])
    arrow = pv.Arrow(start=start, direction=(0.0, 1.0, 0.0), scale=arrow_len)
    plotter.add_mesh(arrow, color="black", name="north_arrow", lighting=False)
    plotter.add_point_labels(
        np.array([start + np.array([0.0, arrow_len * 1.12, 0.0])]),
        ["N (mine grid)"],
        font_size=15,
        text_color="black",
        shape=None,
        show_points=False,
        always_visible=True,
        name="north_arrow_label",
    )
    return Cartography(length, AXIS_TITLES, rl)


def cu_log_class_edges(cu: NDArray[np.float64]) -> tuple[float, ...]:
    """Class limits ``0, f, 2f, 4f, ...`` up to the largest limit not above the largest grade.

    The last entry is infinity (open top class); at most ``MAX_CU_CLASSES`` classes.
    """
    top = float(np.nanmax(cu)) if np.isfinite(cu).any() else CU_CLASS_FLOOR
    edges = [0.0, CU_CLASS_FLOOR]
    while edges[-1] * 2.0 <= top and len(edges) < MAX_CU_CLASSES:
        edges.append(edges[-1] * 2.0)
    edges.append(math.inf)
    return tuple(edges)


def cu_class_of(cu: NDArray[np.float64], edges: tuple[float, ...]) -> NDArray[np.float64]:
    """Class index of each grade (NaN stays NaN)."""
    idx = np.searchsorted(np.asarray(edges[1:-1]), cu, side="right").astype(float)
    return np.where(np.isfinite(cu), idx, np.nan)


def cu_class_labels(edges: tuple[float, ...]) -> list[str]:
    """Text of each class: ``< 0.05``, ``0.05-0.1`` ... ``>= 1.6`` (Cu %)."""
    labels = [f"< {edges[1]:g}"]
    labels += [f"{lo:g}-{hi:g}" for lo, hi in pairwise(edges[1:-1])]
    labels.append(f">= {edges[-2]:g}")
    return labels
