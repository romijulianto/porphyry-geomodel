"""Writers of the estimation plan: kriging neighbourhood analysis and contact analysis."""

import csv
import textwrap
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ContactResult,
    HaloResult,
    KnaResult,
    KnaRow,
    OrientationCandidate,
    OrientationResult,
)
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


def _legend_below(fig: plt.Figure, axes: Sequence[plt.Axes], ncol: int = 3) -> None:
    """One legend under the panels, so it never covers a curve, a bar or a label."""
    for ax in axes:
        handles, labels = ax.get_legend_handles_labels()
        if handles:
            fig.legend(
                handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.03), ncol=ncol,
                fontsize=8, frameon=False,
            )  # fmt: skip
            break
    fig.tight_layout(rect=(0.0, 0.11, 1.0, 1.0))  # the legend sits above the footer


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
        axes[0].set_ylabel("pooled mean over the test blocks")
        fig.suptitle(
            "Kriging neighbourhood analysis (dashed: chosen; the typical-position sweep is "
            "reported, not used for the choice)",
            fontsize=10,
        )
        _footer(fig)
        _legend_below(fig, list(axes))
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
    """``<stem>_profile.csv``, ``<stem>_report.md`` and ``<stem>_profile.png``."""

    def __init__(self, directory: Path, stem: str = "contact") -> None:
        """Write below ``directory`` (``outputs/estimation``); ``stem`` names the files."""
        self._dir = directory
        self._stem = stem

    def write(self, result: ContactResult) -> None:
        """Mean grade per distance bin for each element, the far means and the decision."""
        self._dir.mkdir(parents=True, exist_ok=True)
        a, b = result.params.pair
        with (self._dir / f"{self._stem}_profile.csv").open(
            "w", newline="", encoding="utf-8"
        ) as fh:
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
            ax.grid(alpha=0.25)
        fig.suptitle(f"Contact {a} / {b}: {result.choice.kind} boundary", fontsize=10)
        _footer(fig)
        _legend_below(fig, list(np.atleast_1d(axes)))
        _save(fig, self._dir / f"{self._stem}_profile.png")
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
            f"Figure: `{self._stem}_profile.png`; table: `{self._stem}_profile.csv`.",
        ]
        (self._dir / f"{self._stem}_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )


class FileHaloWriter:
    """``halo_profile.csv``, ``halo_report.md`` and ``halo_profile.png`` (spec 004 AC70)."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory

    def write(self, result: HaloResult) -> None:
        """The profile of halo Cu against distance to the stock, the split and the trends."""
        self._dir.mkdir(parents=True, exist_ok=True)
        prof = result.profile
        with (self._dir / "halo_profile.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["distance_from_m", "distance_to_m", "n", "mean"])
            for lo, hi, n, m in zip(
                prof.edges[:-1], prof.edges[1:], prof.count, prof.mean, strict=True
            ):
                w.writerow([f"{lo:g}", f"{hi:g}", int(n), _num(float(m), 4)])
        self._plot(result)
        e = result.params.element
        lines = [
            "# Proximal halo",
            "",
            "Synthetic, fictional deposit: illustrative only, not JORC 2012 / KCMI 2017 compliant.",
            "",
            f"Halo composites (`HALO_HYP` before the split) against the 3D distance from the block "
            f"that holds them to the nearest block of the modelled stock, bins of "
            f"{result.params.bin_m:g} m. Blocks and composites are split by the same distance.",
            "",
            f"**Decision:** {result.reason}.",
            "",
            f"| Part | Distance (m) | Composites | Mean {e} ({UNITS.get(e, '')}) | CV "
            "| Trend per 100 m | First / last bin mean |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
        for name, t in result.trends:
            lines.append(
                f"| {name} | {t.lo_m:g} to {min(t.hi_m, result.params.max_m):.0f} | {t.n} | "
                f"{_num(t.mean, 4)} | {_num(t.cv, 2)} | {_num(t.slope_per_100m, 4)} | "
                f"{_num(t.end_ratio, 1)} |"
            )
        lines += [
            "",
            "The trend is what a stationary domain should not carry: the least-squares change "
            "of the grade per 100 m of distance from the stock, and the ratio of the mean of the "
            "first to the last distance bin. The split is worth making when each part carries "
            "less of it than the undivided halo.",
            "",
            "Figure: `halo_profile.png`; table: `halo_profile.csv`.",
        ]
        (self._dir / "halo_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )

    def _plot(self, result: HaloResult) -> None:
        prof = result.profile
        e = result.params.element
        fig, ax = plt.subplots(figsize=(8, 4.2))
        twin = ax.twinx()
        twin.bar(prof.centres, prof.count, width=0.9 * np.diff(prof.edges), color=GREY, alpha=0.25)
        twin.set_ylabel("composites")
        ax.set_zorder(twin.get_zorder() + 1)
        ax.patch.set_visible(False)
        ax.plot(prof.centres, prof.mean, "o-", color=BLUE, ms=3, label="halo mean")
        for (name, t), colour in zip(
            [x for x in result.trends if x[0] != "halo (undivided)"],
            (VERMILION, ORANGE),
            strict=False,
        ):
            hi = min(t.hi_m, result.params.max_m)
            ax.hlines(t.mean, t.lo_m, hi, color=colour, lw=2, label=f"{name} mean")
        if result.distance_m > 0:
            ax.axvline(result.distance_m, color="black", ls="--", lw=0.9)
            ax.annotate(
                f"proximal / distal at {result.distance_m:g} m",
                xy=(result.distance_m, 0.97),
                xycoords=("data", "axes fraction"),
                xytext=(4, 0),
                textcoords="offset points",
                fontsize=8,
                va="top",
            )
        ax.set_xlabel("3D distance to the modelled stock (m)")
        ax.set_ylabel(f"{e.capitalize()} mean ({UNITS.get(e, '')})")
        ax.legend(fontsize=7, loc="upper right")
        ax.grid(alpha=0.25)
        ax.set_title("Halo grade against distance to the stock", fontsize=10)
        _footer(fig)
        fig.tight_layout()
        _save(fig, self._dir / "halo_profile.png")


class FileOrientationWriter:
    """``orientation_test.csv`` and ``orientation_test.md`` (spec 004 AC71, ADR-0022)."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation``)."""
        self._dir = directory

    def write(self, result: OrientationResult) -> None:
        """One row per domain and orientation, and the choice."""
        self._dir.mkdir(parents=True, exist_ok=True)
        header = [
            "domain", "element", "orientation", "azimuth_deg", "plunge_deg", "rotation_deg",
            "range_axis1_m", "range_axis2_m", "range_axis3_m", "fit_passed", "n", "mean_error",
            "rmse", "slope", "chosen",
        ]  # fmt: skip
        with (self._dir / "orientation_test.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            for r in result.rows:
                for c in (r.fan, r.geological):
                    if c is None:
                        continue
                    w.writerow(
                        [r.domain, r.element, c.label, *(f"{v:g}" for v in c.orientation),
                         *(f"{v:.0f}" for v in c.ranges), "yes" if c.passed else "no", c.n,
                         _num(c.mean_error, 5), _num(c.rmse, 5), _num(c.slope),
                         "yes" if c.label == r.chosen else ""]
                    )  # fmt: skip
        p = result.params
        az, pl, rot = p.geological
        lines = [
            "# Orientation test: variogram fans against the geological orientation",
            "",
            "Synthetic, fictional deposit: illustrative only, not JORC 2012 / KCMI 2017 compliant.",
            "",
            f"For each main domain the {p.element} variogram is fitted in the orientation the "
            f"fans found and in the geological orientation (azimuth {az:g}, plunge {pl:g}, "
            f"rotation {rot:g}: the stock's elongation, flat). Both are cross-validated by "
            "leaving out one hole at a time and kriging its composites at point support from the "
            "other holes with the same search. The fan orientation is kept only if its RMSE is "
            f"at least {100 * p.rmse_tolerance:g} % lower; a tie goes to the geology. A fan "
            f"whose score varies by less than {100 * p.weak_contrast:g} % has no clear minimum; "
            f"a fan whose angles within {100 * p.flat_tolerance:g} % of the lowest score span "
            f"{p.flat_span_deg:g} degrees or more has a flat bottom, and its angle (on the "
            "vertical fan, the plunge) is undetermined over that span.",
            "",
            "Ranges are the longest of the structures along the axes 1, 2 and 3 of each "
            "orientation, in that order (not ranked by length; `variogram_models.csv` gives each "
            "structure ordered major >= semi-major >= minor).",
            "",
            "| Domain | Orientation | Azimuth / plunge / rotation | Ranges along axes 1 / 2 / 3 "
            "(m) | Fit passed "
            "| Composites | Mean error | RMSE | Slope | Chosen |",
            "|---|---|---|---|---|---:|---:|---:|---:|---|",
        ]
        for r in result.rows:
            for c in (r.fan, r.geological):
                if c is not None:
                    lines.append(_orientation_row(r.domain, c, c.label == r.chosen))
        lines += [
            "",
            "| Domain | Decision | Fans: plane, angle (near-minimum span), contrast "
            "| No clear minimum | Flat bottom: angle undetermined |",
            "|---|---|---|---|---|",
        ]
        for r in result.rows:
            span = {pl: (lo, hi) for pl, lo, hi in r.spans}
            fans = "; ".join(
                f"{pl} {a:g} deg ({_span(*span[pl]) if pl in span else 'n/a'}), {100 * c:.0f} %"
                for pl, a, c in r.contrasts
            )
            lines.append(
                f"| {r.domain} | {r.chosen}: {r.reason} | {fans or 'n/a'} | "
                f"{', '.join(r.weak) or 'none'} | {', '.join(r.undetermined) or 'none'} |"
            )
        lines += ["", "Table: `orientation_test.csv`. Reconciliation with the geology: ADR-0022."]
        (self._dir / "orientation_test.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )


def _span(lo: float, hi: float) -> str:
    return f"{lo:g}" if hi == lo else f"{lo:g} to {hi:g}"


def _orientation_row(domain: str, c: OrientationCandidate, chosen: bool) -> str:
    o = " / ".join(f"{v:g}" for v in c.orientation)
    rng = " / ".join(f"{v:.0f}" for v in c.ranges)
    return (
        f"| {domain} | {c.label} | {o} | {rng} | {'yes' if c.passed else 'no'} | {c.n} | "
        f"{_num(c.mean_error, 4)} | {_num(c.rmse, 4)} | {_num(c.slope)} | "
        f"{'yes' if chosen else ''} |"
    )
