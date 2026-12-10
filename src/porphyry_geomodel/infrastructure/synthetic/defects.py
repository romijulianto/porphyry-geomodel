"""Injection of data defects with an exact record of what was injected.

Every interval defect goes to a different hole, so a root cause is reported once and the
validator count per type can be compared with the manifest.
"""

from typing import Any

import numpy as np
import pandas as pd

from porphyry_geomodel.domain.validation import DefectType
from porphyry_geomodel.infrastructure.synthetic.config import DefectCounts

Tables = dict[str, pd.DataFrame]
Details = dict[str, list[dict[str, Any]]]


def _shift(frame: pd.DataFrame, rows: pd.Index | int, column: str, delta: float) -> None:
    """Add ``delta`` to numeric cells, whether stored as numbers or as formatted strings."""
    if pd.api.types.is_numeric_dtype(frame[column]):
        frame.loc[rows, column] = frame.loc[rows, column] + delta
        return
    index = rows if isinstance(rows, pd.Index) else pd.Index([rows])
    for row in index:
        frame.loc[row, column] = f"{float(frame.loc[row, column]) + delta:.3f}"


def _take(pool: list[str], n: int, label: str) -> list[str]:
    if len(pool) < n:
        raise ValueError(f"not enough holes left to inject {n} x {label}")
    taken = pool[:n]
    del pool[:n]
    return taken


def inject_defects(
    tables: Tables,
    counts: DefectCounts,
    rng: np.random.Generator,
    biased_batch: str | None = None,
) -> Details:
    """Mutate the (string-formatted) tables in place and return per-type injection details."""
    assay, collar, survey = tables["assay"], tables["collar"], tables["survey"]
    details: Details = {}
    pool = [str(h) for h in rng.permutation(sorted(collar["hole_id"].unique()))]
    by_hole = assay.groupby("hole_id").indices

    def interval_row(hole: str, position: int) -> int:
        rows = by_hole[hole]
        return int(rows[position if position >= 0 else len(rows) + position])

    for hole in _take(pool, counts.overlapping_interval, "overlap"):
        row = interval_row(hole, int(rng.integers(5, len(by_hole[hole]) - 5)))
        assay.loc[row, "to_m"] += 1.0
        details.setdefault(DefectType.OVERLAPPING_INTERVAL, []).append(
            {"hole_id": hole, "sample_id": assay.loc[row, "sample_id"]}
        )
    for hole in _take(pool, counts.interval_gap, "gap"):
        row = interval_row(hole, int(rng.integers(5, len(by_hole[hole]) - 5)))
        assay.loc[row, "from_m"] += 0.6
        details.setdefault(DefectType.INTERVAL_GAP, []).append(
            {"hole_id": hole, "sample_id": assay.loc[row, "sample_id"]}
        )
    for hole in _take(pool, counts.from_ge_to, "from>=to"):
        row = interval_row(hole, int(rng.integers(5, len(by_hole[hole]) - 5)))
        f, t = assay.loc[row, "from_m"], assay.loc[row, "to_m"]
        assay.loc[row, ["from_m", "to_m"]] = [t, f]
        details.setdefault(DefectType.FROM_GE_TO, []).append(
            {"hole_id": hole, "sample_id": assay.loc[row, "sample_id"]}
        )
    for hole in _take(pool, counts.interval_beyond_depth, "beyond depth"):
        row = interval_row(hole, -1)
        assay.loc[row, "to_m"] += 2.0
        details.setdefault(DefectType.INTERVAL_BEYOND_DEPTH, []).append(
            {"hole_id": hole, "sample_id": assay.loc[row, "sample_id"]}
        )
    for hole in _take(pool, counts.missing_survey, "missing survey"):
        tables["survey"] = survey = survey[survey["hole_id"] != hole]
        details.setdefault(DefectType.MISSING_SURVEY, []).append({"hole_id": hole})
    # A delivered collar table holds the surveyed fix (easting, ellipsoidal height); an export
    # already reduced to the mine grid holds x_mine and z_rl. The defect moves the same field.
    east, height = ("x_mine", "z_rl") if "x_mine" in collar else ("easting", "ellipsoidal_height_m")
    for hole in _take(pool, counts.duplicate_collar, "duplicate collar"):
        dup = collar[collar["hole_id"] == hole].copy()
        _shift(dup, dup.index, east, 0.8)
        collar = pd.concat([collar, dup], ignore_index=True)
        details.setdefault(DefectType.DUPLICATE_COLLAR, []).append({"hole_id": hole})
    for hole in _take(pool, counts.collar_elevation_outlier, "elevation outlier"):
        idx = collar.index[collar["hole_id"] == hole][0]
        _shift(collar, idx, height, counts.elevation_shift_m)
        details.setdefault(DefectType.COLLAR_ELEVATION_OUTLIER, []).append({"hole_id": hole})
    tables["collar"] = collar

    qc = tables["qc"]
    protected = set(qc["parent_sample_id"]) | set(qc["preceding_sample_id"])
    sampled = assay["sample_status"] == "ASSAYED"  # unsampled (core loss) intervals carry no value
    free = assay.index[~assay["sample_id"].isin(protected) & sampled].to_numpy()
    free = rng.permutation(free)

    pairs = free[: 2 * counts.duplicate_sample_id].reshape(-1, 2)
    for first, second in pairs:
        assay.loc[second, "sample_id"] = assay.loc[first, "sample_id"]
        details.setdefault(DefectType.DUPLICATE_SAMPLE_ID, []).append(
            {"sample_id": assay.loc[first, "sample_id"]}
        )
    remaining = free[2 * counts.duplicate_sample_id :]
    au_numeric = assay.loc[remaining, "au_ppm"].astype(float)
    lowest = au_numeric.sort_values(kind="stable").index[: counts.bdl_string]
    for row in lowest:
        assay.loc[row, "au_ppm"] = "<0.005"
        details.setdefault(DefectType.BDL_STRING, []).append(
            {"sample_id": assay.loc[row, "sample_id"], "element": "au"}
        )
    rest = [r for r in remaining if r not in set(lowest)]
    for k, row in enumerate(rest[: counts.sentinel_value]):
        element = "cu_pct" if k % 2 == 0 else "au_ppm"
        assay.loc[row, element] = "-99"
        details.setdefault(DefectType.SENTINEL_VALUE, []).append(
            {"sample_id": assay.loc[row, "sample_id"], "element": element}
        )
    _mislabel_crms(tables["qc"], counts.crm_mislabel, rng, details, biased_batch)
    return details


def _mislabel_crms(
    qc: pd.DataFrame, n: int, rng: np.random.Generator, details: Details, biased_batch: str | None
) -> None:
    """Relabel ``n`` CRM inserts as another CRM (the measured value stays that of the true CRM).

    Batches that already carry a laboratory bias are skipped, so the mislabel is not confused with
    a failed batch.
    """
    if n <= 0:
        return
    biased = {biased_batch} if biased_batch else set()
    crm_rows = qc.index[(qc["qc_type"] == "crm") & ~qc["batch_id"].isin(biased)].to_numpy()
    ids = sorted(set(qc.loc[qc["qc_type"] == "crm", "crm_id"]))
    for row in rng.choice(crm_rows, size=n, replace=False):
        true_id = qc.loc[row, "crm_id"]
        wrong = ids[(ids.index(true_id) + 1) % len(ids)]
        qc.loc[row, "crm_id"] = wrong
        details.setdefault(DefectType.CRM_MISLABEL, []).append(
            {"sample_id": qc.loc[row, "sample_id"], "labelled_as": wrong, "true_crm": true_id}
        )
