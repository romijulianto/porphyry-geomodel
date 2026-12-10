"""Writers of the estimation plan: kriging neighbourhood analysis and contact analysis."""

import csv
import textwrap
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.estimation_models import ContactResult, KnaResult, KnaRow
from porphyry_geomodel.infrastructure.estimation.charts import (
    BLUE,
    GREY,
    ORANGE,
    VERMILION,
    _footer,
    _save,
    plt,
)

STAGES = ("parent size", "parent size (typical)", "max samples", "min samples", "discretisation")
UNITS = {"cu": "%", "au": "g/t"}


def _size(size: tuple[float, float, float]) -> str:
    return "x".join(f"{v:g}" for v in size)


def _num(v: float, digits: int = 3) -> str:
    return "" if not np.isfinite(v) else f"{v:.{digits}f}"


class FileKnaWriter:
    """``kna.csv``, ``kna_report.md`` and ``kna.png`` below the estimation directory."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory

    def write(self, result: KnaResult) -> None:
        """Table of every candidate, the plan and the reasons, and the metric curves."""
        self._dir.mkdir(parents=True, exist_ok=True)
        header = [
            "stage", "parent_size_m", "discretisation", "min_samples", "max_samples", "n_test",
            "n_estimated", "slope_mean", "slope_median", "kriging_efficiency_mean",
            "sk_mean_weight_mean", "negative_weight_mean", "block_variance_change", "chosen",
        ]  # fmt: skip
        with (self._dir / "kna.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            for r in result.rows:
                w.writerow(
                    [r.stage, _size(r.parent_size), "x".join(map(str, r.discretisation)),
                     r.min_samples, r.max_samples, r.n_test, r.n_estimated, _num(r.slope_mean),
                     _num(r.slope_median), _num(r.efficiency_mean), _num(r.mean_weight_mean),
                     _num(r.negative_weight_mean, 4), _num(r.block_variance_change, 4),
                     "yes" if r.chosen else ""]
                )  # fmt: skip
        self._plot(result)
        p, plan = result.params, result.plan
        lines = [
            "# Kriging neighbourhood analysis",
            "",
            "Synthetic, fictional deposit: illustrative only, not JORC 2012 / KCMI 2017 compliant.",
            "",
            f"Domains {', '.join(p.domains)}, element {p.element}; {p.n_test} test positions per "
            f"domain. Block size and largest neighbourhood are judged on well-informed positions "
            f"(within {p.informed_m:g} m of a composite); the smallest neighbourhood on positions "
            "anywhere in the domain. The parent sweep is repeated on typical positions (those at "
            "the median distance to the nearest composite) and reported, not used for the choice. "
            "Metrics: slope of regression of the true on the estimated "
            "grade, kriging efficiency (BV - KV) / BV, weight simple kriging gives to the mean, "
            "sum of negative ordinary-kriging weights.",
            "",
            f"**Plan:** parent block {_size(plan.parent_size)} m, discretisation "
            f"{'x'.join(map(str, plan.discretisation))}, {plan.min_samples} to "
            f"{plan.max_samples} composites.",
            "",
            *(f"- {reason}" for reason in result.reasons),
            "",
        ]
        for stage in STAGES:
            rows = [r for r in result.rows if r.stage == stage]
            if not rows:
                continue
            where = dict(result.test_positions).get(stage)
            lines += [
                f"## {stage.capitalize()}",
                "",
                *([f"Test positions: {where}.", ""] if where else []),
                "| Parent (m) | Disc. | Min | Max | Estimated | Slope mean | Slope median | KE "
                "| SK mean weight | Neg. weights | BV change | Chosen |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
            lines += [_row(r) for r in rows]
            lines.append("")
        lines.append("Figure: `kna.png`.")
        (self._dir / "kna_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )

    def _plot(self, result: KnaResult) -> None:
        fig, axes = plt.subplots(1, 4, figsize=(16, 4.4))
        where = dict(result.test_positions)
        for ax, stage, x_of, label in (
            (axes[0], "parent size", lambda r: r.parent_size[0], "parent block edge (m)"),
            (axes[1], "parent size (typical)", lambda r: r.parent_size[0], "parent block edge (m)"),
            (axes[2], "max samples", lambda r: r.max_samples, "maximum composites"),
            (axes[3], "min samples", lambda r: r.min_samples, "minimum composites"),
        ):
            title = stage.capitalize() + (f": {where[stage]}" if stage in where else "")
            ax.set_title(textwrap.fill(title, 42), fontsize=8)
            rows = [r for r in result.rows if r.stage == stage]
            if not rows:
                ax.axis("off")
                continue
            x = [x_of(r) for r in rows]
            ax.plot(x, [r.slope_mean for r in rows], "o-", color=BLUE, label="slope of regression")
            ax.plot(
                x,
                [r.efficiency_mean for r in rows],
                "s-",
                color=VERMILION,
                label="kriging efficiency",
            )
            ax.plot(
                x,
                [r.mean_weight_mean for r in rows],
                "^-",
                color=ORANGE,
                label="SK weight of the mean",
            )
            for r, xv in zip(rows, x, strict=True):
                if r.chosen:
                    ax.axvline(xv, color=GREY, ls="--", lw=1.0)
            if stage == "min samples":
                twin = ax.twinx()
                twin.bar(x, [r.n_estimated for r in rows], color=GREY, alpha=0.25, width=1.0)
                twin.set_ylabel("test blocks estimated")
            ax.set_xlabel(label)
            ax.set_ylim(0, 1.05)
            ax.grid(alpha=0.25)
        axes[0].legend(fontsize=7, loc="lower left")
        axes[0].set_ylabel("pooled mean over the test blocks")
        fig.suptitle(
            "Kriging neighbourhood analysis (dashed: chosen; the typical-position sweep is "
            "reported, not used for the choice)",
            fontsize=10,
        )
        _footer(fig)
        fig.tight_layout()
        _save(fig, self._dir / "kna.png")


def _row(r: KnaRow) -> str:
    return (
        f"| {_size(r.parent_size)} | {'x'.join(map(str, r.discretisation))} | {r.min_samples} | "
        f"{r.max_samples} | {r.n_estimated}/{r.n_test} | {_num(r.slope_mean)} | "
        f"{_num(r.slope_median)} | {_num(r.efficiency_mean)} | {_num(r.mean_weight_mean)} | "
        f"{_num(r.negative_weight_mean, 4)} | {_num(r.block_variance_change, 4)} | "
        f"{'yes' if r.chosen else ''} |"
    )


class FileContactWriter:
    """``contact_profile.csv``, ``contact_report.md`` and ``contact_profile.png``."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory

    def write(self, result: ContactResult) -> None:
        """Mean grade per distance bin for each element, the far means and the decision."""
        self._dir.mkdir(parents=True, exist_ok=True)
        a, b = result.params.pair
        with (self._dir / "contact_profile.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["element", "distance_from_m", "distance_to_m", "n", "mean"])
            for element, prof in result.profiles.items():
                for lo, hi, n, m in zip(
                    prof.edges[:-1], prof.edges[1:], prof.count, prof.mean, strict=True
                ):
                    w.writerow([element, f"{lo:g}", f"{hi:g}", int(n), _num(float(m), 4)])
        fig, axes = plt.subplots(1, len(result.profiles), figsize=(6 * len(result.profiles), 3.8))
        for ax, (element, prof) in zip(np.atleast_1d(axes), result.profiles.items(), strict=True):
            twin = ax.twinx()
            twin.bar(
                prof.centres, prof.count, width=0.9 * np.diff(prof.edges), color=GREY, alpha=0.25
            )
            twin.set_ylabel("composites")
            ax.set_zorder(twin.get_zorder() + 1)
            ax.patch.set_visible(False)
            ax.plot(prof.centres, prof.mean, "o-", color=BLUE, label="mean grade")
            ax.axhline(prof.far_a, color=VERMILION, ls=":", label=f"{a} beyond the profile")
            ax.axhline(prof.far_b, color=ORANGE, ls=":", label=f"{b} beyond the profile")
            ax.axvline(0.0, color="black", lw=0.8)
            if result.choice.kind == "soft":
                ax.axvspan(
                    -result.choice.distance_m, result.choice.distance_m, color=GREY, alpha=0.12
                )
            ax.set_xlabel(f"along-hole distance to the contact (m): {a} < 0 < {b}")
            ax.set_ylabel(f"{element.capitalize()} mean ({UNITS.get(element, '')})")
            ax.set_title(element.capitalize(), fontsize=9)
            ax.legend(fontsize=7)
            ax.grid(alpha=0.25)
        fig.suptitle(f"Contact {a} / {b}: {result.choice.kind} boundary", fontsize=10)
        _footer(fig)
        fig.tight_layout()
        _save(fig, self._dir / "contact_profile.png")
        c = result.choice
        lines = [
            f"# Contact analysis {a} / {b}",
            "",
            "Synthetic, fictional deposit: illustrative only, not JORC 2012 / KCMI 2017 compliant.",
            "",
            "Along-hole distance of every composite of the two domains to the nearest change of "
            "domain in its hole (holes that cross the contact only), binned every "
            f"{result.params.bin_m:g} m up to {result.params.max_m:g} m.",
            "",
            f"**Decision: {c.kind} boundary** ({c.reason}).",
            "",
            "Figure: `contact_profile.png`; table: `contact_profile.csv`.",
        ]
        (self._dir / "contact_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )
