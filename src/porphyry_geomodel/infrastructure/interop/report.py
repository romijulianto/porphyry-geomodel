"""Round-trip report of the exchange formats (Markdown and JSON)."""

import json
from collections.abc import Sequence
from pathlib import Path

from porphyry_geomodel.application.export_interop import TOLERANCE_M, FormatResult


class MarkdownInteropReport:
    """Writes ``interop_report.md`` and ``interop_report.json`` into a directory."""

    def __init__(self, directory: Path) -> None:
        """Write into ``directory``."""
        self._dir = directory

    def write(self, results: Sequence[FormatResult]) -> None:
        """Write the table of formats, files and round-trip errors."""
        self._dir.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Exchange formats: self round-trip check",
            "",
            f"Tolerance (AC20): {TOLERANCE_M:g} m. Geometry is compared after this repository's own "
            "writer output is read back by its own reader (a self round trip). The `csv-*` rows are "
            "CSV sets laid out with a package's usual column names; no file was opened in "
            "Leapfrog, Micromine, Datamine, Surpac or any other package.",
            "",
            "| Format | Files | Compared | Max error (m) | Self round trip |",
            "|---|---:|---|---:|---|",
        ]
        for r in results:
            name = r.format_name
            if name.startswith("csv-"):  # a layout, not a test in the package
                name += f" ({name.removeprefix('csv-').title()}-style layout)"
            lines.append(
                f"| {name} | {len(r.files)} | {', '.join(r.compared) or 'tables only'} "
                f"| {r.max_error_m:.2e} | {'pass' if r.passed else 'FAIL'} |"
            )
        (self._dir / "interop_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )
        payload = [
            {
                "format": r.format_name,
                "files": [p.name for p in r.files],
                "compared": list(r.compared),
                "max_error_m": r.max_error_m,
                "passed": r.passed,
            }
            for r in results
        ]
        (self._dir / "interop_report.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
