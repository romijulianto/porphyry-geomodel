"""Writes the curated dataset, the curation log and a report (``CurationStore``)."""

import csv
from collections import defaultdict
from pathlib import Path

from porphyry_geomodel.application.results import ValidationReport
from porphyry_geomodel.domain.curation import CurationResult
from porphyry_geomodel.domain.drillhole import Assay

EXAMPLES_PER_RULE = 3


def _num(value: float | None, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


class CsvCurationStore:
    """Curated tables as CSV, plus ``curation_log.csv`` and ``curation_report.md``.

    The layout is the raw one, so the CSV repository can read it; ``assay.csv`` gains the two
    value-flag columns because the curated value of a below-detection result (half the detection
    limit) can no longer be told apart from a measured one without them.
    """

    def __init__(self, data_dir: Path, report_dir: Path) -> None:
        """``data_dir`` receives the curated tables, ``report_dir`` the log and the report."""
        self._data = data_dir
        self._report = report_dir

    def save(self, result: CurationResult, residual: ValidationReport) -> None:
        """Write every file (LF endings, fixed decimals, deterministic order)."""
        self._data.mkdir(parents=True, exist_ok=True)
        self._report.mkdir(parents=True, exist_ok=True)
        db = result.database
        self._write(
            "collar.csv",
            ["hole_id", "x_mine", "y_mine", "z_rl", "max_depth", "hole_type", "drilled_on"],
            [
                [
                    c.hole_id,
                    _num(c.x, 2),
                    _num(c.y, 2),
                    _num(c.z, 2),
                    _num(c.max_depth, 2),
                    c.hole_type,
                    c.drilled_on.isoformat() if c.drilled_on else "",
                ]
                for c in db.collars
            ],
        )
        self._write(
            "survey.csv",
            ["hole_id", "depth", "azimuth", "dip"],
            [[s.hole_id, _num(s.depth, 2), _num(s.azimuth, 2), _num(s.dip, 2)] for s in db.surveys],
        )
        self._write(
            "assay.csv",
            [
                "sample_id",
                "hole_id",
                "from_m",
                "to_m",
                "cu_pct",
                "au_ppm",
                "batch_id",
                "cu_flag",
                "au_flag",
            ],
            [self._assay_row(a) for a in db.assays],
        )
        self._write(
            "lithology.csv",
            ["hole_id", "from_m", "to_m", "lith_code", "weathering"],
            [
                [x.hole_id, _num(x.from_m, 2), _num(x.to_m, 2), x.lith_code, x.weathering]
                for x in db.lithologies
            ],
        )
        self._write(
            "qc.csv",
            [
                "sample_id",
                "batch_id",
                "qc_type",
                "crm_id",
                "parent_sample_id",
                "preceding_sample_id",
                "cu_pct",
                "au_ppm",
            ],
            [
                [
                    q.sample_id,
                    q.batch_id,
                    q.qc_type.value,
                    q.crm_id or "",
                    q.parent_sample_id or "",
                    q.preceding_sample_id or "",
                    _num(q.cu_pct, 4),
                    _num(q.au_ppm, 4),
                ]
                for q in db.qc_samples
            ],
        )
        self._write(
            "crm.csv",
            ["crm_id", "cu_cert", "cu_sd", "au_cert", "au_sd"],
            [[c.crm_id, c.cu_cert, c.cu_sd, c.au_cert, c.au_sd] for c in db.crms],
        )
        self._write(
            "curation_log.csv",
            ["rule", "table", "hole_id", "key", "detail"],
            [[a.rule, a.table, a.hole_id, a.key, a.detail] for a in result.actions],
            directory=self._report,
        )
        self._write(
            "excluded_holes.csv",
            ["hole_id", "reason"],
            [[e.hole_id, e.reason] for e in result.excluded],
            directory=self._report,
        )
        (self._report / "curation_report.md").write_text(
            self._markdown(result, residual), encoding="utf-8", newline="\n"
        )

    @staticmethod
    def _assay_row(a: Assay) -> list[str]:
        return [
            a.sample_id,
            a.hole_id,
            _num(a.from_m, 2),
            _num(a.to_m, 2),
            _num(a.cu_pct, 5),
            _num(a.au_ppm, 5),
            a.batch_id,
            a.cu_flag.value,
            a.au_flag.value,
        ]

    def _write(
        self,
        name: str,
        header: list[str],
        rows: list[list[object]] | list[list[str]],
        directory: Path | None = None,
    ) -> None:
        with ((directory or self._data) / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    @staticmethod
    def _markdown(result: CurationResult, residual: ValidationReport) -> str:
        n_out = len(result.excluded)
        lines = [
            "# Database curation report",
            "",
            "Synthetic, fictional data (Bukit Hijau). Every change below is a rule applied to a",
            "record and logged in `curation_log.csv`; nothing is changed silently.",
            "",
            f"- Holes in the raw database: {result.n_holes_in}",
            f"- Holes excluded from modelling: {n_out}",
            f"- Holes in the curated database: {len(result.database.collars)}",
            f"- Errors left after curation (re-validated): {residual.error_count}",
            "",
            "## Actions by rule",
            "",
            "| Rule | Count |",
            "|---|---:|",
            *[f"| {r} | {n} |" for r, n in sorted(result.counts_by_rule().items())],
            "",
            "## Excluded holes",
            "",
        ]
        if result.excluded:
            lines += ["| Hole | Reason |", "|---|---|"]
            lines += [f"| {e.hole_id} | {e.reason} |" for e in result.excluded]
        else:
            lines.append("None.")
        lines += ["", "## Warnings retained after curation", ""]
        counts = residual.counts_by_type()
        if counts:
            lines += ["| Defect type | Count |", "|---|---:|"]
            lines += [
                f"| {t.value} | {n} |" for t, n in sorted(counts.items(), key=lambda k: k[0].value)
            ]
        else:
            lines.append("None.")
        by_rule = defaultdict(list)
        for a in result.actions:
            by_rule[a.rule].append(a)
        lines += ["", "## Examples", ""]
        for rule, items in sorted(by_rule.items()):
            lines.append(f"### {rule}")
            lines += [f"- `{a.hole_id}` {a.key}: {a.detail}" for a in items[:EXAMPLES_PER_RULE]]
            lines.append("")
        return "\n".join(lines)
