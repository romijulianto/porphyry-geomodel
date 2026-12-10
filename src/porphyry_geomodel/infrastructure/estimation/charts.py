"""matplotlib figures of the estimation step (Agg backend, no GUI)."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    EdaResult,
    EstimationResult,
    ResourceResult,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimate_validation import SwathProfile
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS

Array = NDArray[np.float64]
DISCLAIMER = "Synthetic, fictional deposit - illustrative only, not JORC 2012 / KCMI 2017 compliant"
# Okabe-Ito colour-blind-safe palette
BLUE, ORANGE, GREEN, VERMILION, GREY, BLACK = (
    "#0072B2", "#E69F00", "#009E73", "#D55E00", "#7f7f7f", "#000000",
)  # fmt: skip
ELEMENT_LABEL = {"cu": "Cu (%)", "au": "Au (g/t)"}


def _save(fig: plt.Figure, path: Path, dpi: int = 130) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def _footer(fig: plt.Figure) -> None:
    fig.text(0.5, -0.02, DISCLAIMER, ha="center", va="top", fontsize=7, color=GREY)


def plot_declustering(eda: EdaResult, path: Path) -> None:
    """Declustered mean against cell size (relative to the naive mean) per domain."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, e in zip(axes, ("cu", "au"), strict=True):
        for name, dom in eda.domains.items():
            d = dom.decluster[e]
            ax.plot(d.sizes, np.array(d.means) / d.naive_mean, marker="o", ms=3, label=name)
            ax.plot(
                [d.cell_size_m], [d.declustered_mean / d.naive_mean], marker="*", ms=11, color=BLACK
            )
        ax.axhline(1.0, color=GREY, lw=0.8)
        ax.set_xlabel("cell size (m)")
        ax.set_ylabel(f"declustered / naive mean of {ELEMENT_LABEL[e]}")
        ax.grid(alpha=0.25)
    axes[0].legend(fontsize=7)
    fig.suptitle("Cell declustering: star = chosen size (minimum declustered mean)", fontsize=10)
    _footer(fig)
    _save(fig, path)


def plot_swaths(
    profiles: dict[str, SwathProfile], title: str, element: str, path: Path, min_count: int = 5
) -> None:
    """Swath plots (mean per slice) along X, Y and Z for ok / nn / composites / truth.

    Grey bars: composites per slice (bars scaled to a quarter of the panel height).
    """
    style = {
        "ok": ("OK blocks", BLUE, "-"),
        "nn": ("NN blocks", ORANGE, "-"),
        "composites": ("composites", BLACK, ":"),
        "truth": ("true field", GREEN, "--"),
    }
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.4), sharey=True)
    for ax, axis in zip(axes, ("x", "y", "z"), strict=True):
        prof = profiles[axis]
        for key, (label, color, ls) in style.items():
            if key not in prof.means:
                continue
            y = np.where(prof.counts[key] >= min_count, prof.means[key], np.nan)
            ax.plot(prof.centres, y, color=color, ls=ls, lw=1.6, label=label)
        if "composites" in prof.counts:
            bars = ax.twinx()
            width = float(np.diff(prof.centres).min()) if len(prof.centres) > 1 else 1.0
            bars.bar(prof.centres, prof.counts["composites"], width=0.8 * width, color=GREY,
                     alpha=0.2, label="composites per slice")  # fmt: skip
            bars.set_ylim(0, max(int(prof.counts["composites"].max()), 1) * 4)
            bars.set_yticks([])
            ax.set_zorder(bars.get_zorder() + 1)
            ax.patch.set_visible(False)
        ax.set_xlabel({"x": "easting", "y": "northing", "z": "RL"}[axis] + " (m)")
        ax.grid(alpha=0.25)
    axes[0].set_ylabel(ELEMENT_LABEL[element])
    axes[0].legend(fontsize=7)
    fig.suptitle(f"Swath plots (informed blocks): {title}", fontsize=10)
    _footer(fig)
    _save(fig, path)


def plot_truth_scatter(
    est: EstimationResult, truth: dict[str, Array], path: Path, seed: int = 1
) -> None:
    """Estimate against true value at block centres (Cu and Au, OK and NN)."""
    rng = np.random.default_rng(seed)
    fig, axes = plt.subplots(2, 2, figsize=(8, 7))
    for row, e in enumerate(("cu", "au")):
        for col, method in enumerate(("ok", "nn")):
            ax = axes[row, col]
            x, y = truth[e], est.estimates[method][e]
            ok = ~(np.isnan(x) | np.isnan(y))
            idx = np.flatnonzero(ok)
            if len(idx) > 15000:
                idx = rng.choice(idx, 15000, replace=False)
            ax.scatter(x[idx], y[idx], s=2, alpha=0.25, color=BLUE if method == "ok" else ORANGE)
            top = float(np.nanmax(np.r_[x[idx], y[idx]])) if len(idx) else 1.0
            ax.plot([0, top], [0, top], color=BLACK, lw=0.8)
            ax.set_xlabel(f"true {ELEMENT_LABEL[e]}")
            ax.set_ylabel(f"{method.upper()} {ELEMENT_LABEL[e]}")
            ax.grid(alpha=0.25)
            ax.set_title(f"{method.upper()} vs true, {e.upper()}", fontsize=9)
    _footer(fig)
    _save(fig, path)


def _grid(blocks: BlockModel, values: Array) -> Array:
    d = blocks.definition
    return values.reshape(d.nz, d.ny, d.nx)


def plot_visual_check(
    blocks: BlockModel, eda: EdaResult, est: EstimationResult, path_section: Path, path_plan: Path
) -> None:
    """E-W section and plan with the composites drawn over the kriged blocks (same colour scale)."""
    d = blocks.definition
    cu_grid = _grid(blocks, est.estimates["ok"]["cu"])
    por = est.domain_index == ALL_DOMAINS.index("POR_HYP")
    cen = d.centroids()
    y0 = float(np.median(cen[por, 1])) if por.any() else float(cen[:, 1].mean())
    z0 = float(np.median(cen[por, 2])) if por.any() else float(cen[:, 2].mean())
    iy = int(np.clip(np.floor((y0 - d.y0) / d.dy), 0, d.ny - 1))
    iz = int(np.clip(np.floor((z0 - d.z0) / d.dz), 0, d.nz - 1))
    vmax = (
        float(np.nanpercentile(est.estimates["ok"]["cu"], 99))
        if np.isfinite(est.estimates["ok"]["cu"]).any()
        else 1.0
    )
    xyz = np.vstack([s.xyz for s in eda.samples.values()])
    cu = np.concatenate([s.values["cu"] for s in eda.samples.values()])
    (xmin, xmax), (ymin, ymax), (zmin, zmax) = d.extent()
    yc = d.y0 + (iy + 0.5) * d.dy
    zc = d.z0 + (iz + 0.5) * d.dz
    slab = np.abs(xyz[:, 1] - yc) <= 25.0
    fig, ax = plt.subplots(figsize=(9, 5))
    im = ax.imshow(
        cu_grid[:, iy, :],
        origin="lower",
        extent=(xmin, xmax, zmin, zmax),
        cmap="viridis",
        vmin=0,
        vmax=vmax,
        aspect="equal",
    )
    ax.scatter(
        xyz[slab, 0],
        xyz[slab, 2],
        c=cu[slab],
        s=7,
        cmap="viridis",
        vmin=0,
        vmax=vmax,
        edgecolors="black",
        linewidths=0.6,
    )
    ax.set_xlabel("easting (m)")
    ax.set_ylabel("RL (m)")
    ax.set_title(
        f"Section N {yc:.0f} (composites within 25 m) over OK Cu blocks\n(circles = composites; white = air, dyke or not estimated)",
        fontsize=9,
    )
    fig.colorbar(im, ax=ax, label="Cu (%)", shrink=0.8)
    _footer(fig)
    _save(fig, path_section)
    slab = np.abs(xyz[:, 2] - zc) <= 15.0
    fig, ax = plt.subplots(figsize=(7, 6.5))
    im = ax.imshow(
        cu_grid[iz],
        origin="lower",
        extent=(xmin, xmax, ymin, ymax),
        cmap="viridis",
        vmin=0,
        vmax=vmax,
        aspect="equal",
    )
    ax.scatter(
        xyz[slab, 0],
        xyz[slab, 1],
        c=cu[slab],
        s=7,
        cmap="viridis",
        vmin=0,
        vmax=vmax,
        edgecolors="black",
        linewidths=0.6,
    )
    ax.set_xlabel("easting (m)")
    ax.set_ylabel("northing (m)")
    ax.set_title(
        f"Plan RL {zc:.0f} (composites within 15 m) over OK Cu blocks\n(circles = composites; white = air, dyke or not estimated)",
        fontsize=9,
    )
    fig.colorbar(im, ax=ax, label="Cu (%)", shrink=0.8)
    _footer(fig)
    _save(fig, path_plan)


def plot_grade_tonnage(result: ResourceResult, path: Path) -> None:
    """Tonnes and mean grades above each Cu cut-off (Indicated + Inferred)."""
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.bar(
        result.curve_cutoffs,
        result.curve_tonnes / 1e6,
        width=0.04,
        color="#c9d6e2",
        label="tonnes (Mt)",
    )
    ax.set_xlabel("Cu cut-off (%)")
    ax.set_ylabel("tonnes above cut-off (Mt)")
    ax2 = ax.twinx()
    ax2.plot(result.curve_cutoffs, result.curve_cu, color=BLUE, marker="o", ms=3, label="Cu (%)")
    ax2.plot(
        result.curve_cutoffs, result.curve_au, color=ORANGE, marker="s", ms=3, label="Au (g/t)"
    )
    ax2.set_ylabel("mean grade above cut-off")
    for c in result.params.cutoffs_cu_pct:
        ax.axvline(c, color=GREY, lw=0.6, ls=":")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper center")
    ax.set_title("Grade-tonnage curve, Indicated + Inferred (illustrative)", fontsize=10)
    _footer(fig)
    _save(fig, path)


def plot_nsr_grade_tonnage(result: ResourceResult, path: Path) -> None:
    """Tonnes, Cu, Au and CuEq above each NSR cut-off: the basis of the statement (AC76)."""
    curve = result.nsr_curve
    if curve is None:
        return
    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    width = 0.8 * float(np.min(np.diff(curve.cutoffs))) if len(curve.cutoffs) > 1 else 1.0
    ax.bar(curve.cutoffs, curve.tonnes / 1e6, width=width, color="#c9d6e2", label="tonnes (Mt)")
    ax.set_xlabel("NSR cut-off (US$/t)")
    ax.set_ylabel("tonnes above cut-off (Mt)")
    ax2 = ax.twinx()
    ax2.plot(curve.cutoffs, curve.cu, color=BLUE, marker="o", ms=3, label="Cu (%)")
    ax2.plot(curve.cutoffs, curve.au, color=ORANGE, marker="s", ms=3, label="Au (g/t)")
    ax2.plot(curve.cutoffs, curve.cueq, color=VERMILION, marker="^", ms=3, label="CuEq (%)")
    ax2.set_ylabel("mean grade above cut-off (Cu, CuEq %; Au g/t)")
    ax.axvline(curve.statement_cutoff, color="black", lw=0.9, ls="--")
    ax.annotate(
        f"statement cut-off US${curve.statement_cutoff:g}/t",
        xy=(curve.statement_cutoff, 0.97),
        xycoords=("data", "axes fraction"),
        xytext=(4, 0),
        textcoords="offset points",
        fontsize=8,
        va="top",
    )
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper right")
    ax.set_title(
        "Grade-tonnage on the statement basis: classified blocks in the pit shell, by NSR",
        fontsize=10,
    )
    _footer(fig)
    fig.tight_layout()
    _save(fig, path)


def plot_ofr_comparison(
    deposits_t_mt: Array,
    deposits_cu: Array,
    deposits_se_asia: NDArray[np.bool_],
    synthetic: list[tuple[float, float, float]],
    path: Path,
) -> None:
    """Tonnage against Cu grade of USGS OFR 2008-1155 deposits with the synthetic deposit."""
    fig, ax = plt.subplots(figsize=(7.5, 5))
    other = ~deposits_se_asia
    ax.scatter(
        deposits_cu[other],
        deposits_t_mt[other],
        s=10,
        color=GREY,
        alpha=0.5,
        label="USGS porphyry Cu deposits (world)",
    )
    ax.scatter(
        deposits_cu[deposits_se_asia],
        deposits_t_mt[deposits_se_asia],
        s=14,
        color=BLUE,
        alpha=0.8,
        label="South-East Asia",
    )
    syn_cu = [s[1] for s in synthetic]
    syn_t = [s[2] / 1e6 for s in synthetic]
    ax.plot(syn_cu, syn_t, color=VERMILION, lw=1.2, zorder=4)
    ax.scatter(
        syn_cu,
        syn_t,
        s=70,
        marker="*",
        color=VERMILION,
        edgecolor=BLACK,
        zorder=5,
        label="Bukit Hijau (synthetic), cut-offs 0.2 / 0.3 / 0.4 % Cu",
    )
    for c, g, t in synthetic:
        ax.annotate(f"{c:g} %", (g, t / 1e6), textcoords="offset points", xytext=(6, 4), fontsize=7)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("average Cu grade (%)")
    ax.set_ylabel("tonnage (Mt)")
    ax.grid(alpha=0.25, which="both")
    ax.legend(fontsize=7, loc="lower left")
    ax.set_title("Tonnage versus grade: synthetic deposit against USGS OFR 2008-1155", fontsize=10)
    fig.text(
        0.5,
        -0.02,
        DISCLAIMER + "; reference points are real public data",
        ha="center",
        va="top",
        fontsize=7,
        color=GREY,
    )
    _save(fig, path)
