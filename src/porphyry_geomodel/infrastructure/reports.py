"""Validation report writer (``validation_report.md`` and ``issues.csv``)."""

import csv
from collections import defaultdict
from pathlib import Path

from porphyry_geomodel.application.results import ValidationReport

EXAMPLES_PER_TYPE = 5


class FileValidationReportWriter:
    """Writes the report as Markdown plus a machine-readable CSV of every issue."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def write(self, report: ValidationReport) -> None:
        """Write both files into the configured directory."""
        self._dir.mkdir(parents=True, exist_ok=True)
        with (self._dir / "issues.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["defect_type", "severity", "table", "hole_id", "key", "message"])
            for i in report.issues:
                w.writerow(
                    [i.defect_type.value, i.severity.value, i.table, i.hole_id, i.key, i.message]
                )
        (self._dir / "validation_report.md").write_text(
            self._markdown(report), encoding="utf-8", newline="\n"
        )

    @staticmethod
    def _markdown(report: ValidationReport) -> str:
        lines = [
            "# Drillhole database validation report",
            "",
            "Synthetic, fictional data (Bukit Hijau). Rules are strategy classes; one per defect type.",
            "",
            "## Tables checked",
            "",
            "| Table | Records |",
            "|---|---:|",
            *[f"| {t} | {n} |" for t, n in report.tables_checked.items()],
            "",
            f"## Result: {len(report.issues)} issues, {report.error_count} errors",
            "",
        ]
        if report.is_clean:
            return "\n".join([*lines, "No issues found.", ""])
        by_type = defaultdict(list)
        for i in report.issues:
            by_type[i.defect_type].append(i)
        lines += ["| Defect type | Severity | Count |", "|---|---|---:|"]
        for t, items in sorted(by_type.items(), key=lambda kv: kv[0].value):
            lines.append(f"| {t.value} | {items[0].severity.value} | {len(items)} |")
        lines += ["", "## Examples", ""]
        for t, items in sorted(by_type.items(), key=lambda kv: kv[0].value):
            lines.append(f"### {t.value}")
            lines += [f"- `{i.hole_id}` {i.key}: {i.message}" for i in items[:EXAMPLES_PER_TYPE]]
            if len(items) > EXAMPLES_PER_TYPE:
                lines.append(f"- ... and {len(items) - EXAMPLES_PER_TYPE} more (see `issues.csv`)")
            lines.append("")
        return "\n".join(lines)
