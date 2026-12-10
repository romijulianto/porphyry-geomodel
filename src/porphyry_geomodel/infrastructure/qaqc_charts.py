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
}


class MatplotlibQaqcCharts:
    """Writes CRM control charts, blank chart, duplicate scatter and HARD plot as PNG files."""

    def __init__(
        self, directory: Path, warn_sd: float = 2.0, fail_sd: float = 3.0, hard_max: float = 0.10
    ) -> None:
        self._dir = directory
        self._warn, self._fail, self._hard_max = warn_sd, fail_sd, hard_max

    def render(self, review: QaqcReview) -> None:
        """Draw every chart and write ``qaqc_summary.json``."""
        self._dir.mkdir(parents=True, exist_ok=True)
        for element in LABEL:
            self._crm_chart(review, element)
            self._blank_chart(review, element)
        self._duplicate_charts(review)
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
                ax.scatter(a, b, s=8, color="#4c78a8", alpha=0.6)
                ax.plot(lim, lim, color="#555555", lw=1, label="1:1")
                for f in (1.2, 1 / 1.2):
                    ax.plot(lim, [lim[0] * f, lim[1] * f], color="#f2a541", ls="--", lw=1)
                ax.set_xscale("log")
                ax.set_yscale("log")
                ax.set_xlim(lim)
                ax.set_ylim(lim)
            ax.set_xlabel(f"Original {LABEL[element]}")
            ax.set_ylabel(f"Duplicate {LABEL[element]}")
            ax.set_title(f"Field duplicates, {LABEL[element]} (±20 % dashed)")
            ax = axes[1, col]
            if pairs:
                hards = np.sort([p.hard for p in pairs]) * 100
                rank = np.arange(1, len(hards) + 1) / len(hards) * 100
                ax.plot(rank, hards, color="#4c78a8", lw=1.5)
                ax.axhline(
                    self._hard_max * 100,
                    color="#c0392b",
                    ls="--",
                    lw=1,
                    label=f"HARD limit {self._hard_max * 100:g} %",
                )
                ax.axvline(90, color="#555555", ls=":", lw=1, label="90th percentile")
                ax.legend(fontsize=8)
            ax.set_xlabel("Percentile of pairs (ranked)")
            ax.set_ylabel("HARD (%)")
            ax.set_title(f"HARD plot, {LABEL[element]}")
        fig.tight_layout()
        fig.savefig(self._dir / "duplicates.png", dpi=130)
        plt.close(fig)

    def _summary(self, review: QaqcReview) -> None:
        summary = {
            "flagged_batches": list(review.flagged_batches),
            "contaminated_blanks": list(review.contaminated_blanks),
            "hard_p90": review.hard_p90,
            "duplicate_pass_fraction": review.duplicate_pass_fraction,
            "n_crm_results": len(review.crm_results),
            "n_blank_results": len(review.blank_results),
            "n_duplicate_pairs": len(review.duplicate_pairs),
        }
        (self._dir / "qaqc_summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
