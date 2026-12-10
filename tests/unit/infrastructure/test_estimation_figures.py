"""Labels and colour ramp of the estimation figures (spec 004 AC76)."""

from pathlib import Path
from types import SimpleNamespace

import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.colors import LogNorm

from porphyry_geomodel.infrastructure.estimation import charts
from porphyry_geomodel.infrastructure.estimation.charts import (
    axis_label,
    declustering_label,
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


def test_a_declustering_ratio_axis_carries_no_grade_unit() -> None:
    assert "%" not in declustering_label("cu")
    assert "g/t" not in declustering_label("au")
    assert "Cu" in declustering_label("cu")
    assert "ratio" in declustering_label("cu")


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


def _overlapping_labels(fig: plt.Figure) -> list[tuple[str, str]]:
    """Pairs of axis titles and axis labels whose drawn boxes overlap."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()  # type: ignore[attr-defined]
    texts = [
        (t.get_text(), t.get_window_extent(renderer))
        for ax in fig.axes
        for t in (ax.title, ax.xaxis.label, ax.yaxis.label)
        if t.get_text()
    ]
    return [
        (a, b)
        for i, (a, box_a) in enumerate(texts)
        for b, box_b in texts[i + 1 :]
        if box_a.overlaps(box_b)
    ]


def test_the_truth_scatter_labels_do_not_overlap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    figures: list[plt.Figure] = []
    monkeypatch.setattr(charts, "_save", lambda fig, path, dpi=130: figures.append(fig))
    rng = np.random.default_rng(5)
    truth = {e: rng.lognormal(np.log(0.1), 0.8, 500) for e in ("cu", "au")}
    est = SimpleNamespace(
        estimates={
            m: {e: v * rng.lognormal(0, 0.2, 500) for e, v in truth.items()} for m in ("ok", "nn")
        }
    )
    charts.plot_truth_scatter(est, truth, tmp_path / "truth.png")  # type: ignore[arg-type]
    fig = figures[0]
    try:
        assert _overlapping_labels(fig) == []
        assert "OK vs true, Cu" in [ax.get_title() for ax in fig.axes]
    finally:
        plt.close(fig)


def test_the_grade_tonnage_grade_axis_carries_the_units(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    figures: list[plt.Figure] = []
    monkeypatch.setattr(charts, "_save", lambda fig, path, dpi=130: figures.append(fig))
    cut = np.array([0.0, 0.2, 0.4])
    result = SimpleNamespace(
        curve_cutoffs=cut,
        curve_tonnes=np.array([9e8, 6e7, 2e7]),
        curve_cu=np.array([0.05, 0.35, 0.5]),
        curve_au=np.array([0.05, 0.32, 0.44]),
        params=SimpleNamespace(cutoffs_cu_pct=(0.2, 0.4)),
    )
    charts.plot_grade_tonnage(result, tmp_path / "gt.png")  # type: ignore[arg-type]
    fig = figures[0]
    try:
        grade_axis = fig.axes[1].get_ylabel()
        assert "%" in grade_axis
        assert "g/t" in grade_axis
        assert _overlapping_labels(fig) == []
    finally:
        plt.close(fig)
