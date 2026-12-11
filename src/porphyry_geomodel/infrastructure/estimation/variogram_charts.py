"""Variogram figure: standardised experimental variograms, model, fans and acceptance (AC28)."""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import FittedVariogram
from porphyry_geomodel.domain.variogram_axes import principal_structures
from porphyry_geomodel.domain.variography import model_gamma_along
from porphyry_geomodel.infrastructure.estimation.charts import (
    BLUE,
    GREY,
    ORANGE,
    VERMILION,
    _footer,
    _save,
    plt,
    standardised_label,
)

Array = NDArray[np.float64]


def trend_plunge(vector: Array) -> tuple[float, float]:
    """Trend (clockwise from north) and plunge (positive down) of a line."""
    v = np.asarray(vector, dtype=float)
    if v[2] > 0:
        v = -v
    trend = float(np.degrees(np.arctan2(v[0], v[1])) % 360.0)
    plunge = float(np.degrees(np.arcsin(np.clip(-v[2], -1.0, 1.0))))
    return trend, plunge


def plot_variograms(fit: FittedVariogram, path: Path) -> None:
    """Standardised experimental variograms (used lags filled), model and the acceptance test."""
    m = fit.model
    var = fit.sample_variance if fit.sample_variance > 0 else 1.0
    n_panels = len(fit.experimental) + (1 if fit.fans else 0)
    cols = 3
    rows = int(np.ceil(n_panels / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(13, 3.7 * rows), squeeze=False)
    flat = axes.ravel()
    misfit = fit.assessment.misfit if fit.assessment is not None else ()
    windows = fit.fit_window or tuple(np.ones(len(e.lags), bool) for e in fit.experimental)
    for k, (e, d, w) in enumerate(zip(fit.experimental, fit.directions, windows, strict=True)):
        ax = flat[k]
        ok = np.isfinite(e.gamma) & (e.pairs > 0)
        size = 10 + 60 * e.pairs / max(int(e.pairs.max()), 1)
        used, skipped = ok & w, ok & ~w
        ax.scatter(e.lags[used], e.gamma[used], s=size[used], color=BLUE, label="used in the fit")
        ax.scatter(
            e.lags[skipped], e.gamma[skipped], s=size[skipped], facecolors="none",
            edgecolors=BLUE, label="not used (beyond the stationary window)",
        )  # fmt: skip
        top = max(float(e.lags.max()) if e.lags.size else 1.0, 1.0)
        lags = np.linspace(0.5, top, 150)
        ax.plot(lags, model_gamma_along(m, d, lags) / var, color=VERMILION, lw=1.8, label="model")
        ax.axhline(1.0, color=GREY, ls="--", lw=0.8)
        ax.axhline(m.nugget / var, color=ORANGE, ls=":", lw=1.0, label="nugget")
        trend, plunge = trend_plunge(d)
        score = f"; misfit {misfit[k]:.3f}" if k < len(misfit) and misfit[k] == misfit[k] else ""
        ax.set_title(f"{e.direction}: {trend:.0f}/{plunge:.0f}{score}", fontsize=9)
        ax.set_xlabel("lag (m)")
        ax.set_ylim(0, max(1.4, float(np.nanmax(e.gamma)) * 1.05 if ok.any() else 1.4))
        ax.grid(alpha=0.25)
    flat[0].set_ylabel(standardised_label(m.element))
    flat[0].legend(fontsize=7, loc="lower right")
    k = len(fit.experimental)
    if fit.fans:
        ax = flat[k]
        for fan, colour in zip(fit.fans, (BLUE, VERMILION, ORANGE), strict=False):
            ax.plot(fan.angles_deg, fan.score, marker="o", ms=3, color=colour, label=fan.plane)
            ax.axvline(fan.chosen_deg, color=colour, ls=":", lw=0.8)
        ax.set_xlabel("azimuth / plunge / rotation (deg)")
        ax.set_ylabel("mean standardised variogram to 100 m")
        ax.set_title("fans: lowest = most continuous", fontsize=9)
        ax.legend(fontsize=7)
        ax.grid(alpha=0.25)
        k += 1
    for ax in flat[k:]:
        ax.axis("off")
    # each structure in its principal form: ranges major / semi-major / minor and the
    # trend/plunge of each axis (spec 005 AC94); a zonal axis carries its declared cap
    structs = " + ".join(
        f"{p.sill / var:.2f} {p.kind[:3]} "
        + "/".join(f"{r:.0f}{'z' if z else ''}" for r, z in zip(p.ranges, p.zonal, strict=True))
        + " m ("
        + ", ".join("{:03.0f}/{:02.0f}".format(*trend_plunge(v)) for v in p.axes)
        + ")"
        for p in principal_structures(m)
    )
    verdict = fit.assessment.summary() if fit.assessment is not None else "no acceptance test"
    frame = "; unfolded against the base of the sheet" if fit.frame is not None else ""
    fig.suptitle(
        f"{m.domain} {m.element.upper()}: fitting frame azimuth {m.azimuth_deg:.0f}, plunge "
        f"{m.plunge_deg:.0f}, rotation {m.rotation_deg:.0f}{frame}\n"
        f"model (sill 1): nugget {m.nugget / var:.3f} ({fit.nugget_source}) + {structs}; "
        "ranges major/semi-major/minor (z: zonal, declared cap)\n"
        f"acceptance: {verdict}",
        fontsize=9,
    )
    _footer(fig)
    fig.tight_layout()
    _save(fig, path)
