"""Labels and colour ramp of the estimation figures (spec 004 AC76)."""

import numpy as np
from matplotlib.colors import LogNorm

from porphyry_geomodel.infrastructure.estimation.charts import (
    axis_label,
    grade_norm,
    standardised_label,
)


def test_plan_and_section_axes_say_they_are_in_the_mine_grid() -> None:
    assert axis_label("x") == "X (mine grid, m)"
    assert axis_label("y") == "Y (mine grid, m)"
    assert axis_label("z") == "RL (m)"


def test_a_standardised_variogram_axis_carries_no_grade_unit() -> None:
    label = standardised_label("cu")
    assert "%" not in label
    assert "g/t" not in standardised_label("au")
    assert "Cu" in label
    assert "sill 1" in label


def test_the_grade_ramp_is_logarithmic_and_spans_the_grade_range() -> None:
    rng = np.random.default_rng(3)
    halo = rng.lognormal(np.log(0.03), 0.6, 5000)
    stock = rng.lognormal(np.log(0.4), 0.3, 1000)
    values = np.r_[halo, stock, np.nan, 0.0]
    norm = grade_norm(values)
    assert isinstance(norm, LogNorm)
    assert norm.vmin is not None
    assert norm.vmax is not None
    assert 0.0 < norm.vmin < float(np.percentile(halo, 5))  # the halo is not one flat colour
    assert norm.vmax > float(np.median(stock))  # the stock is not saturated at its median
    # halo and stock grades fall far apart on the ramp, not in the bottom tenth together
    assert float(norm(np.median(stock))) - float(norm(np.median(halo))) > 0.4


def test_the_grade_ramp_survives_an_empty_estimate() -> None:
    norm = grade_norm(np.full(4, np.nan))
    assert isinstance(norm, LogNorm)
    assert norm.vmin is not None
    assert norm.vmax is not None
    assert 0.0 < norm.vmin < norm.vmax
