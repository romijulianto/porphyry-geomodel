"""EDA figures: top-cut evidence (log-probability plot, cutting curve) and composite lengths."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from porphyry_geomodel.application.estimation_models import ELEMENTS, DomainEda, DomainSamples
from porphyry_geomodel.domain.top_cut import log_probability
from porphyry_geomodel.infrastructure.estimation.charts import (
    BLUE,
    ELEMENT_LABEL,
    GREY,
    ORANGE,
    VERMILION,
    _footer,
    _save,
)

_PROB_TICKS = (0.01, 0.1, 0.5, 0.9, 0.99, 0.999)


def plot_top_cut(eda: DomainEda, samples: DomainSamples, path: Path) -> None:
    """Log-probability plot and cutting curve of Cu and Au of one domain, with the decision."""
    from statistics import NormalDist

    nd = NormalDist()
    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    for row, e in enumerate(ELEMENTS):
        choice = eda.top_cut[e]
        lp = log_probability(samples.raw[e], samples.lengths)
        ax = axes[row, 0]
        ax.scatter(
            lp.normal_scores, lp.values, s=4, color=BLUE, label="composites (length-weighted)"
        )
        slope, intercept = choice.line
        if np.isfinite(slope):
            z = np.linspace(lp.normal_scores.min(), lp.normal_scores.max(), 50)
            ax.plot(z, np.exp(slope * z + intercept), color=GREY, lw=1.2,
                    label="main population (P50-P95 fit)")  # fmt: skip
        if choice.cap is not None:
            ax.axhline(choice.cap, color=VERMILION, lw=1.4, label=f"cap {choice.cap:.3g}")
        ax.set_yscale("log")
        ax.set_xticks([nd.inv_cdf(p) for p in _PROB_TICKS])
        ax.set_xticklabels([f"{100 * p:g}" for p in _PROB_TICKS])
        ax.set_xlabel("cumulative probability (%)")
        ax.set_ylabel(ELEMENT_LABEL[e])
        ax.grid(alpha=0.25, which="both")
        ax.legend(fontsize=7, loc="upper left")
        ax2 = axes[row, 1]
        curve = choice.curve
        ax2.plot(curve.caps, 100 * curve.metal_removed, color=VERMILION, marker="o", ms=3,
                 label="metal removed (%)")  # fmt: skip
        ax2.set_xlabel(f"candidate cap {ELEMENT_LABEL[e]} (P90 to maximum)")
        ax2.set_ylabel("metal removed (%)")
        ax3 = ax2.twinx()
        ax3.plot(curve.caps, curve.cv, color=ORANGE, ls="--", label="CV after capping")
        ax3.set_ylabel("CV")
        if choice.cap is not None:
            ax2.axvline(choice.cap, color=VERMILION, lw=1.0, ls=":")
        ax2.grid(alpha=0.25)
        d = choice.deciles
        verdict = (
            "no cap" if choice.cap is None
            else f"cap {choice.cap:.3g}: {choice.samples_cut} cut, "
                 f"{100 * choice.metal_removed:.2f} % metal removed"
        )  # fmt: skip
        ax2.set_title(
            f"{verdict}; CV {choice.cv_raw:.2f}; top decile {100 * d.top_decile_share:.0f} %, "
            f"top percentile {100 * d.top_percentile_share:.1f} % of metal",
            fontsize=8,
        )
    fig.suptitle(f"Top-cut analysis: {eda.domain}", fontsize=10)
    fig.tight_layout()
    _footer(fig)
    _save(fig, path)


def plot_composite_lengths(lengths: dict[str, np.ndarray], nominal: float, path: Path) -> None:
    """Histogram of composite lengths per estimation domain (log count axis)."""
    fig, ax = plt.subplots(figsize=(7, 3.6))
    top = max((float(v.max()) for v in lengths.values() if v.size), default=nominal)
    bins = np.arange(0.0, top + 0.5, 0.5)
    ax.hist(list(lengths.values()), bins=bins, label=list(lengths), stacked=True)
    ax.axvline(nominal, color=GREY, ls="--", lw=0.8)
    ax.axvline(0.5 * nominal, color=VERMILION, ls=":", lw=1.0, label="exclusion limit")
    ax.set_yscale("log")
    ax.set_xlabel("composite length (m)")
    ax.set_ylabel("composites")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.25)
    fig.suptitle("Composite lengths by estimation domain", fontsize=10)
    _footer(fig)
    _save(fig, path)
