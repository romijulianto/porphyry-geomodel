"""Writes composites and capping thresholds as CSV (``CompositeStore``)."""

import csv
from collections.abc import Sequence
from pathlib import Path

from porphyry_geomodel.application.results import CompositeResult
from porphyry_geomodel.domain.composite import Composite


class CsvCompositeStore:
    """``composites.csv`` and ``cap_thresholds.csv`` in a processed-data directory."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def save(self, result: CompositeResult, composites: Sequence[Composite]) -> None:
        """Write both files (deterministic formatting)."""
        self._dir.mkdir(parents=True, exist_ok=True)

        def fmt(v: float | None, nd: int) -> str:
            return "" if v is None else f"{v:.{nd}f}"

        with (self._dir / "composites.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                [
                    "hole_id",
                    "from_m",
                    "to_m",
                    "domain",
                    "x",
                    "y",
                    "z",
                    "cu_pct",
                    "au_ppm",
                    "cu_capped_pct",
                    "au_capped_ppm",
                    "cu_length_m",
                    "au_length_m",
                ]
            )
            for c in composites:
                w.writerow(
                    [
                        c.hole_id,
                        fmt(c.from_m, 2),
                        fmt(c.to_m, 2),
                        c.domain,
                        fmt(c.x, 2),
                        fmt(c.y, 2),
                        fmt(c.z, 2),
                        fmt(c.cu_pct, 5),
                        fmt(c.au_ppm, 5),
                        fmt(c.cu_capped_pct, 5),
                        fmt(c.au_capped_ppm, 5),
                        fmt(c.cu_length, 3),
                        fmt(c.au_length, 3),
                    ]
                )
        with (self._dir / "cap_thresholds.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["domain", "n_composites", "cu_cap_pct", "au_cap_ppm"])
            for domain, t in result.thresholds.items():
                w.writerow([domain, t.n, fmt(t.cu, 5), fmt(t.au, 5)])
        if result.rejected:
            with (self._dir / "composite_rejected_holes.csv").open(
                "w", newline="", encoding="utf-8"
            ) as fh:
                w = csv.writer(fh, lineterminator="\n")
                w.writerow(["hole_id", "reason"])
                w.writerows(sorted(result.rejected.items()))
