"""USGS OFR 2008-1155 porphyry copper deposits of the world: tonnage and Cu grade for the chart.

The tab-delimited file ``PorCuTX2008.txt`` is fetched by ``pgm external`` (Mac Roman encoding).
The parser mirrors ``ofr_deposits.read_deposits`` but keeps every country, because the
grade-tonnage comparison is global; South-East Asian deposits are flagged for highlighting.
"""

import csv
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.ofr_deposits import SE_ASIA


def read_reference(
    path: Path,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
    """Tonnage (Mt), Cu grade (%) and an South-East Asia flag of deposits with both values."""
    with path.open(newline="", encoding="mac_roman") as fh:
        rows = list(csv.reader(fh, delimiter="\t"))
    col = {name.strip(): i for i, name in enumerate(rows[0])}
    seen: set[str] = set()
    tonnage: list[float] = []
    grade: list[float] = []
    asia: list[bool] = []
    for row in rows[1:]:
        if len(row) <= max(col["DepositID"], col["Tonnage"], col["Copper grade"], col["Country"]):
            continue
        deposit_id = row[col["DepositID"]].strip()
        if deposit_id in seen:
            continue
        seen.add(deposit_id)
        try:
            t, cu = float(row[col["Tonnage"]]), float(row[col["Copper grade"]])
        except ValueError:
            continue
        if t > 0 and cu > 0:
            tonnage.append(t)
            grade.append(cu)
            asia.append(row[col["Country"]].strip() in SE_ASIA)
    return np.array(tonnage), np.array(grade), np.array(asia, dtype=bool)
