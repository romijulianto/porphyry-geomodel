"""Writes the re-assay request list and the failed-batch impact analysis (``QaqcActionWriter``)."""

import csv
from pathlib import Path

from porphyry_geomodel.application.results import QaqcReview


class CsvQaqcActionStore:
    """``reassay_requests.csv``, ``batch_impact.csv`` and ``qaqc_actions.md`` in one directory."""

    def __init__(self, directory: Path) -> None:
        """``directory`` is created on first write."""
        self._dir = directory

    def write(self, review: QaqcReview) -> None:
        """Write the three files (LF endings, deterministic order)."""
        self._dir.mkdir(parents=True, exist_ok=True)
        self._csv(
            "reassay_requests.csv",
            ["sample_id", "hole_id", "from_m", "to_m", "batch_id", "reason", "detail"],
            [
                [
                    r.sample_id,
                    r.hole_id,
                    f"{r.from_m:.2f}",
                    f"{r.to_m:.2f}",
                    r.batch_id,
                    r.reason,
                    r.detail,
                ]
                for r in review.reassay_requests
            ],
        )
        self._csv(
            "batch_impact.csv",
            [
                "batch_id",
                "n_samples",
                "metres",
                "holes",
                "mean_cu_pct",
                "mean_au_ppm",
                "cu_bias_pct",
                "au_bias_pct",
                "cu_overstated_pct_m",
                "share_of_metres_pct",
            ],
            [
                [
                    i.batch_id,
                    i.n_samples,
                    f"{i.metres:.1f}",
                    ";".join(i.holes),
                    f"{i.mean_cu_pct:.4f}",
                    f"{i.mean_au_ppm:.4f}",
                    f"{i.cu_bias_pct:.2f}",
                    f"{i.au_bias_pct:.2f}",
                    f"{i.cu_overstated_pct_m:.3f}",
                    f"{i.share_of_metres_pct:.3f}",
                ]
                for i in review.impact
            ],
        )
        (self._dir / "qaqc_actions.md").write_text(
            self._markdown(review), encoding="utf-8", newline="\n"
        )

    def _csv(self, name: str, header: list[str], rows: list[list[object]]) -> None:
        with (self._dir / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    @staticmethod
    def _markdown(review: QaqcReview) -> str:
        lines = [
            "# QA/QC actions",
            "",
            "Synthetic, fictional data (Bukit Hijau). The review does not only report: it asks.",
            "",
            f"- Failed batches: {', '.join(review.flagged_batches) or 'none'}",
            f"- Contaminated blanks: {', '.join(review.contaminated_blanks) or 'none'}",
            f"- CRM mislabels: {', '.join(m.sample_id + ' (labelled ' + m.labelled_as + ', matches ' + m.matches + ')' for m in review.mislabels) or 'none'}",
            f"- Re-assay requests: {len(review.reassay_requests)}",
            "",
            "## Impact of the failed batches if their assays are used as reported",
            "",
        ]
        if review.impact:
            lines += [
                "| Batch | Samples | Metres | Cu bias % | Au bias % | Cu metal (% m) overstated | Share of metres % |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
            lines += [
                f"| {i.batch_id} | {i.n_samples} | {i.metres:.0f} | {i.cu_bias_pct:+.1f} | "
                f"{i.au_bias_pct:+.1f} | {i.cu_overstated_pct_m:.2f} | {i.share_of_metres_pct:.2f} |"
                for i in review.impact
            ]
        else:
            lines.append("No failed batch.")
        lines += ["", "## Duplicates by type", ""]
        if review.duplicate_summary:
            lines += [
                "| Type | Element | Pairs | HARD p90 % | Limit % | Within limit % |",
                "|---|---|---:|---:|---:|---:|",
            ]
            lines += [
                f"| {d.duplicate_type} | {d.element} | {d.n_pairs} | {d.hard_p90 * 100:.1f} | "
                f"{d.limit * 100:.0f} | {d.pass_fraction * 100:.0f} |"
                for d in review.duplicate_summary
            ]
        return "\n".join(lines) + "\n"
