"""Writes text reports into a directory (``ReportFileSink``)."""

from pathlib import Path


class DirectoryReportSink:
    """Write named text files below one directory (created on first use)."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def write(self, name: str, text: str) -> Path:
        """Write ``text`` to ``<directory>/<name>`` with LF endings."""
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / name
        path.write_text(text, encoding="utf-8", newline="\n")
        return path
