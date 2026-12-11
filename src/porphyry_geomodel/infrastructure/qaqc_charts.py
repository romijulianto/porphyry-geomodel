"""Matplotlib QA/QC charts and summary (``QaqcRenderer``)."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: never open a window

import matplotlib.pyplot as plt
import numpy as np

from porphyry_geomodel.application.results import QaqcReview
from porphyry_geomodel.domain.qaqc import QcStatus

LABEL = {"cu_pct": "Cu (%)", "au_ppm": "Au (g/t)"}
STATUS_COLOUR = {
    QcStatus.OK: "#4c78a8",
    QcStatus.WARNING: "#f2a541",
    QcStatus.CONSECUTIVE_WARNING: "#d95f02",
    QcStatus.FAILURE: "#c0392b",
    QcStatus.MISLABEL: "#7b4ea3",
}
TYPE_COLOUR = {"field": "#4c78a8", "coarse": "#59a14f", "pulp": "#b07aa1"}


class MatplotlibQaqcCharts:
    """Writes CRM control charts, blank chart, duplicate scatter and HARD plot as PNG files."""

    def __init__(
        self,
        directory: Path,
        warn_sd: float = 2.0,
        fail_sd: float = 3.0,
        hard_max: float = 0.10,
        hard_limits: dict[str, float] | None = None,
    ) -> None:
        """``hard_limits`` gives the HARD limit of each duplicate type (default ``hard_max``)."""
        self._dir = directory
        self._warn, self._fail, self._hard_max = warn_sd, fail_sd, hard_max
        self._limits = hard_limits or {}

    def render(self, review: QaqcReview) -> None:
        """Draw every chart and write ``qaqc_summary.json``."""
        self._dir.mkdir(parents=True, exist_ok=True)
        for element in LABEL:
            self._crm_chart(review, element)
            self._blank_chart(review, element)
            self._bias_chart(review, element)
        self._duplicate_charts(review)
        self._umpire_charts(review)
        self._summary(review)

    def _crm_chart(self, review: QaqcReview, element: str) -> None:
        crm_ids = sorted({r.crm_id for r in review.crm_results})
        fig, axes = plt.subplots(len(crm_ids), 1, figsize=(11, 3.0 * len(crm_ids)), squeeze=False)
        flagged = set(review.flagged_batches)
        for ax, crm_id in zip(axes[:, 0], crm_ids, strict=True):
            rows = [r for r in review.crm_results if r.crm_id == crm_id and r.element == element]
            ax.axhline(0, color="#555555", lw=1)
            for k, ls in ((self._warn, "--"), (self._fail, "-")):
                for sign in (1, -1):
                    ax.axhline(
                        sign * k, color="#c0392b" if k == self._fail else "#f2a541", ls=ls, lw=1
                    )
            ax.plot(
                [r.run_index for r in rows], [r.z for r in rows], color="#9aa5b1", lw=0.6, zorder=1
            )
            for status, colour in STATUS_COLOUR.items():
                pts = [r for r in rows if r.status is status]
                ax.scatter(
                    [r.run_index for r in pts],
                    [r.z for r in pts],
                    s=14 if status is QcStatus.OK else 36,
                    color=colour,
                    label=status.value,
                    zorder=3,
                )
            for r in rows:
                if r.batch_id in flagged and r.status in (
                    QcStatus.FAILURE,
                    QcStatus.CONSECUTIVE_WARNING,
                ):
                    ax.annotate(
                        r.batch_id,
                        (r.run_index, r.z),
                        textcoords="offset points",
                        xytext=(4, 6),
                        fontsize=7,
                        color="#c0392b",
                    )
            ax.set_ylabel(f"{crm_id}  z-score (SD)")
            ax.set_ylim(
                -max(5.0, self._fail + 1), max(7.0, max((r.z for r in rows), default=0) + 1)
            )
        axes[0, 0].legend(ncol=4, fontsize=8, loc="upper left")
        axes[-1, 0].set_xlabel("Run order of the CRM within its series")
        fig.suptitle(
            f"CRM control charts, {LABEL[element]}: warning at ±{self._warn:g} SD, failure at ±{self._fail:g} SD"
        )
        fig.tight_layout()
        fig.savefig(self._dir / f"crm_control_{element}.png", dpi=130)
        plt.close(fig)

    def _bias_chart(self, review: QaqcReview, element: str) -> None:
        """Moving-average bias of each CRM (% of the certified value): a drift shows up here."""
        series = [m for m in review.moving_bias if m.element == element]
        fig, ax = plt.subplots(figsize=(11, 3.8))
        ax.axhline(0.0, color="#555555", lw=1)
        for band in (-5.0, 5.0):
            ax.axhline(band, color="#f2a541", ls="--", lw=1)
        flagged = set(review.flagged_batches)
        for m in series:
            ax.plot(m.run_index, m.bias_pct, lw=1.4, label=f"{m.crm_id} ({m.window}-point mean)")
            for i, b in zip(m.run_index, m.batch_ids, strict=True):
                if b in flagged:
                    ax.axvline(i, color="#c0392b", alpha=0.08, lw=3)
        ax.set_xlabel("Run order of the CRM within its series")
        ax.set_ylabel("Bias (% of certified)")
        ax.set_title(
            f"Moving-average CRM bias, {LABEL[element]} (±5 % dashed, failed batches shaded)"
        )
        ax.legend(fontsize=8, ncol=3)
        fig.tight_layout()
        fig.savefig(self._dir / f"crm_bias_{element}.png", dpi=130)
        plt.close(fig)

    def _blank_chart(self, review: QaqcReview, element: str) -> None:
        rows = [b for b in review.blank_results if b.element == element]
        fig, ax = plt.subplots(figsize=(11, 3.6))
        x = np.arange(len(rows))
        ok = [i for i, b in enumerate(rows) if not b.exceeds]
        bad = [i for i, b in enumerate(rows) if b.exceeds]
        ax.scatter(
            x[ok], [rows[i].measured for i in ok], s=8, color="#4c78a8", label="blank within limit"
        )
        ax.scatter(
            x[bad],
            [rows[i].measured for i in bad],
            s=40,
            color="#c0392b",
            label="above action limit",
        )
        if rows:
            ax.axhline(rows[0].limit, color="#c0392b", ls="--", lw=1, label="action limit (n x DL)")
        for i in bad:
            ax.annotate(
                rows[i].sample_id,
                (i, rows[i].measured),
                textcoords="offset points",
                xytext=(4, 4),
                fontsize=7,
            )
        ax.set_yscale("log")
        ax.set_xlabel("Blank sequence (batch order)")
        ax.set_ylabel(LABEL[element])
        ax.set_title(f"Blank samples, {LABEL[element]}")
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(self._dir / f"blank_{element}.png", dpi=130)
        plt.close(fig)

    def _duplicate_charts(self, review: QaqcReview) -> None:
        fig, axes = plt.subplots(2, 2, figsize=(11, 9))
        for col, element in enumerate(LABEL):
            pairs = [p for p in review.duplicate_pairs if p.element == element]
            ax = axes[0, col]
            if pairs:
                a, b = np.array([p.original for p in pairs]), np.array([p.duplicate for p in pairs])
                lim = (min(a.min(), b.min()) * 0.8, max(a.max(), b.max()) * 1.2)
                kinds = np.array([p.duplicate_type for p in pairs])
                for kind, colour in TYPE_COLOUR.items():
                    sel = kinds == kind
                    ax.scatter(a[sel], b[sel], s=10, color=colour, alpha=0.7, label=kind)
                ax.legend(fontsize=8)
                ax.plot(lim, lim, color="#555555", lw=1, label="1:1")
                for f in (1.2, 1 / 1.2):
                    ax.plot(lim, [lim[0] * f, lim[1] * f], color="#f2a541", ls="--", lw=1)
                ax.set_xscale("log")
                ax.set_yscale("log")
                ax.set_xlim(lim)
                ax.set_ylim(lim)
            ax.set_xlabel(f"Original {LABEL[element]}")
            ax.set_ylabel(f"Duplicate {LABEL[element]}")
            ax.set_title(f"Duplicates (field, coarse, pulp), {LABEL[element]} (±20 % dashed)")
            ax = axes[1, col]
            if pairs:
                for kind, colour in TYPE_COLOUR.items():
                    own = [p for p in pairs if p.duplicate_type == kind]
                    if not own:
                        continue
                    hards = np.sort([p.hard for p in own]) * 100
                    rank = np.arange(1, len(hards) + 1) / len(hards) * 100
                    limit = self._limits.get(kind, self._hard_max)
                    ax.plot(
                        rank, hards, color=colour, lw=1.5, label=f"{kind} (limit {limit * 100:g} %)"
                    )
                    ax.axhline(limit * 100, color=colour, ls="--", lw=1)
                ax.axvline(90, color="#555555", ls=":", lw=1, label="90th percentile")
                ax.legend(fontsize=8)
            ax.set_xlabel("Percentile of pairs (ranked)")
            ax.set_ylabel("HARD (%)")
            ax.set_title(f"HARD plot, {LABEL[element]}")
        fig.tight_layout()
        fig.savefig(self._dir / "duplicates.png", dpi=130)
        plt.close(fig)

    def _umpire_charts(self, review: QaqcReview) -> None:
        """Umpire against original (log-log, 1:1 and RMA line) and the HARD curve, per element."""
        if review.umpire is None:
            return
        for stats in review.umpire.statistics:
            element = stats.element
            pairs = review.umpire.pairs.get(element, ())
            fig, (ax, bx) = plt.subplots(1, 2, figsize=(11, 4.8))
            if pairs and stats.n_pairs:
                o, u = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
                keep = (o > 0) & (u > 0)
                o, u = o[keep], u[keep]
                lim = (min(o.min(), u.min()) * 0.8, max(o.max(), u.max()) * 1.25)
                ax.scatter(o, u, s=10, color="#4c78a8", alpha=0.6, label="pulps")
                ax.plot(lim, lim, color="#555555", lw=1, label="1:1")
                xs = np.array(lim)
                ax.plot(
                    xs,
                    stats.rma.intercept + stats.rma.slope * xs,
                    color="#c0392b",
                    lw=1.3,
                    label=f"RMA slope {stats.rma.slope:.3f}",
                )
                ax.set_xscale("log")
                ax.set_yscale("log")
                ax.set_xlim(lim)
                ax.set_ylim(lim)
                ax.legend(fontsize=8)
                h = np.sort(np.abs(u - o) / (u + o))  # HARD = |a - b| / (a + b)
                rank = np.arange(1, len(h) + 1) / len(h) * 100
                bx.plot(rank, h * 100, color="#4c78a8", lw=1.5)
                bx.axhline(stats.limits.hard_p90_max * 100, color="#c0392b", ls="--", lw=1)
                bx.axvline(90, color="#555555", ls=":", lw=1)
            verdict = "pass" if stats.passed else "FAIL (" + ", ".join(stats.failures) + ")"
            ax.set_xlabel(f"Original (routine laboratory) {LABEL[element]}")
            ax.set_ylabel(f"Umpire {LABEL[element]}")
            ax.set_title(
                f"Umpire check {LABEL[element]}: bias {stats.bias_pct:+.1f} % "
                f"[{stats.bias_ci_pct[0]:+.1f}, {stats.bias_ci_pct[1]:+.1f}], {verdict}",
                fontsize=9,
            )
            bx.set_xlabel("Percentile of pairs (ranked)")
            bx.set_ylabel("HARD (%)")
            bx.set_title(
                f"HARD p90 {stats.hard_p90 * 100:.1f} % (limit {stats.limits.hard_p90_max * 100:g} %)",
                fontsize=9,
            )
            fig.tight_layout()
            fig.savefig(self._dir / f"umpire_{element}.png", dpi=130)
            plt.close(fig)

    def _summary(self, review: QaqcReview) -> None:
        summary = {
            "flagged_batches": list(review.flagged_batches),
            "contaminated_blanks": list(review.contaminated_blanks),
            "mislabels": [
                {"sample_id": m.sample_id, "labelled_as": m.labelled_as, "matches": m.matches}
                for m in review.mislabels
            ],
            "n_reassay_requests": len(review.reassay_requests),
            "duplicate_summary": [
                {
                    "type": d.duplicate_type,
                    "element": d.element,
                    "n_pairs": d.n_pairs,
                    "hard_p90": d.hard_p90,
                    "limit": d.limit,
                    "pass_fraction": d.pass_fraction,
                }
                for d in review.duplicate_summary
            ],
            "hard_p90": review.hard_p90,
            "duplicate_pass_fraction": review.duplicate_pass_fraction,
            "n_crm_results": len(review.crm_results),
            "n_blank_results": len(review.blank_results),
            "n_duplicate_pairs": len(review.duplicate_pairs),
        }
        if review.umpire is not None:
            summary["umpire"] = {
                "laboratory": review.umpire.laboratory,
                "n_samples": review.umpire.n_samples,
                "n_failed_batch_excluded": review.umpire.n_failed_batch_excluded,
                "elements": [
                    {
                        "element": s.element,
                        "n_pairs": s.n_pairs,
                        "bias_pct": s.bias_pct,
                        "bias_ci_pct": list(s.bias_ci_pct),
                        "weighted_bias_pct": s.weighted_bias_pct,
                        "rma_slope": s.rma.slope,
                        "rma_intercept": s.rma.intercept,
                        "hard_p50": s.hard_p50,
                        "hard_p90": s.hard_p90,
                        "hard_p95": s.hard_p95,
                        "passed": s.passed,
                        "failures": list(s.failures),
                    }
                    for s in review.umpire.statistics
                ],
            }
        (self._dir / "qaqc_summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
