"""The true geology along the holes, as written by the synthetic generator (``true_log.csv``)."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd


class CsvTrueGeologyLog:
    """``TrueGeologySource`` reading ``true_log.csv`` (hole, from, to, lithology, weathering)."""

    def __init__(self, path: Path) -> None:
        """Load the file; a missing file gives an empty source (every hole unknown)."""
        self._by_hole: dict[str, pd.DataFrame] = {}
        if path.exists():
            table = pd.read_csv(path, dtype={"hole_id": str, "lith_code": str, "weathering": str})
            self._by_hole = {str(h): g.reset_index(drop=True) for h, g in table.groupby("hole_id")}

    def __bool__(self) -> bool:
        """True when the file had records."""
        return bool(self._by_hole)

    def codes_at(self, hole_id: str, depths: Sequence[float]) -> tuple[list[str], list[str]] | None:
        """True lithology and weathering codes at downhole depths."""
        rows = self._by_hole.get(hole_id)
        if rows is None:
            return None
        idx = np.clip(
            np.searchsorted(rows["to_m"].to_numpy(), np.asarray(depths, dtype=float), side="right"),
            0,
            len(rows) - 1,
        )
        return (
            [str(c) for c in rows["lith_code"].to_numpy()[idx]],
            [str(c) for c in rows["weathering"].to_numpy()[idx]],
        )
