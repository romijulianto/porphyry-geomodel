"""A second, independent defect injector for the blind validation test (spec 004, AC62).

It shares nothing with ``defects.py``: its own seed, its own catalogue, its own record of what was
done. The catalogue mixes types that resemble the original ones (a swapped from/to, a collar
elevation, a sentinel-like value) with types that no validation rule was written against. The
rules are then run on the result and recall is reported as measured; the rules are not tuned to it.

Each defect goes to its own hole, or to its own batch for a laboratory-level change, so that an
issue can be attributed to one defect. The input tables are not modified.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from porphyry_geomodel.application.score_blind_defects import InjectedDefect
from porphyry_geomodel.infrastructure.synthetic.assay_store import flatten_originals, rebuild_store

Tables = dict[str, pd.DataFrame]
FOOT_PER_METRE = 1.0 / 0.3048  # the international foot is exactly 0.3048 m


class _Ctx:
    """Working state of one injection run."""

    def __init__(
        self,
        tables: Tables,
        rng: np.random.Generator,
        undulation: Callable[[float, float], float] | None = None,
    ) -> None:
        self.undulation = undulation
        self.t = tables
        self.rng = rng
        self.next_id = 0
        qc = tables["qc"]
        self.protected = set(qc["parent_sample_id"]) | set(qc["preceding_sample_id"])

    def new_sample_id(self) -> str:
        self.next_id += 1
        return f"BX{self.next_id:05d}"

    def assay_rows(self, hole: str, *, runs: int = 1) -> list[int]:
        """Index labels of ``runs`` consecutive routine samples in the middle of a hole.

        The samples are not QC parents or neighbours, so a change does not become a QC finding, and
        a run of several is contiguous in depth (no unsampled interval inside it).
        """
        a = self.t["assay"]
        rows = a.index[(a["hole_id"] == hole) & (a["sample_status"] == "ASSAYED")].tolist()
        ok = [
            i
            for i in range(3, len(rows) - 3 - runs)
            if all(a.loc[r, "sample_id"] not in self.protected for r in rows[i : i + runs])
            and all(
                abs(a.loc[p, "to_m"] - a.loc[n, "from_m"]) < 1e-6
                for p, n in zip(rows[i : i + runs - 1], rows[i + 1 : i + runs], strict=True)
            )
        ]
        if not ok:
            raise ValueError(f"no usable samples in hole {hole}")
        start = int(self.rng.choice(ok))
        return rows[start : start + runs]

    def station(self, hole: str) -> int:
        s = self.t["survey"]
        rows = s.index[(s["hole_id"] == hole)].tolist()
        return int(self.rng.choice(rows[1:-1] if len(rows) > 3 else rows))


def _swapped_from_to(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    a.loc[row, ["from_m", "to_m"]] = [a.loc[row, "to_m"], a.loc[row, "from_m"]]
    return InjectedDefect("swapped_from_to", "key", hole, (str(a.loc[row, "sample_id"]),))


def _duplicated_assay_row(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    copy = a.loc[[row]].copy()
    new_id = c.new_sample_id()
    copy["sample_id"] = new_id
    c.t["assay"] = pd.concat([a, copy], ignore_index=True)
    return InjectedDefect(
        "duplicated_assay_row", "key", hole, (str(a.loc[row, "sample_id"]), new_id)
    )


def _duplicated_survey_station(c: _Ctx, hole: str) -> InjectedDefect:
    s = c.t["survey"]
    row = c.station(hole)
    c.t["survey"] = pd.concat([s, s.loc[[row]]], ignore_index=True)
    return InjectedDefect("duplicated_survey_station", "hole", hole, (), "station depth repeated")


def _write_number(
    df: pd.DataFrame, index: object, column: str, value: float, decimals: int
) -> None:
    """Write ``value`` and keep the column's form: a column delivered as text stays text."""
    if pd.api.types.is_numeric_dtype(df[column]):
        df.loc[index, column] = value
    else:
        df.loc[index, column] = f"{value:.{decimals}f}"


def _delivered(col: pd.DataFrame) -> bool:
    """True for a collar table delivered as surveyed (SRGI2013 fix and ellipsoidal height)."""
    return "x_mine" not in col.columns


def _collar_elevation_feet(c: _Ctx, hole: str) -> InjectedDefect:
    col = c.t["collar"]
    column, decimals = ("ellipsoidal_height_m", 3) if _delivered(col) else ("z_rl", 2)
    row = col.index[col["hole_id"] == hole][0]
    _write_number(col, row, column, float(col.loc[row, column]) * FOOT_PER_METRE, decimals)
    return InjectedDefect(
        "collar_elevation_feet", "hole", hole, (), f"{column} multiplied by 3.2808"
    )


def _collar_xy_swapped(c: _Ctx, hole: str) -> InjectedDefect:
    col = c.t["collar"]
    m = col["hole_id"] == hole
    xy = ["easting", "northing"] if _delivered(col) else ["x_mine", "y_mine"]
    col.loc[m, xy] = col.loc[m, xy[::-1]].to_numpy()
    return InjectedDefect("collar_xy_swapped", "hole", hole, (), f"{xy[0]} and {xy[1]} exchanged")


def _height_without_geoid(c: _Ctx, hole: str) -> InjectedDefect:
    """An orthometric height H delivered in the ellipsoidal-height column (N not added)."""
    col = c.t["collar"]
    if not _delivered(col) or c.undulation is None:
        raise ValueError("height_without_geoid needs a delivered collar table and the geoid")
    row = col.index[col["hole_id"] == hole][0]
    n = c.undulation(float(col.loc[row, "easting"]), float(col.loc[row, "northing"]))
    h = float(col.loc[row, "ellipsoidal_height_m"]) - n
    _write_number(col, row, "ellipsoidal_height_m", h, 3)
    return InjectedDefect(
        "height_without_geoid", "hole", hole, (), f"ellipsoidal height lowered by N = {n:.2f} m"
    )


def _cell_decimal_shift(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    a.loc[row, "cu_pct"] = f"{float(a.loc[row, 'cu_pct']) * 10.0:.4f}"
    return InjectedDefect(
        "cell_decimal_shift", "key", hole, (str(a.loc[row, "sample_id"]),), "Cu times 10"
    )


def _negative_grade(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    a.loc[row, "cu_pct"] = f"-{float(a.loc[row, 'cu_pct']) + 0.05:.4f}"
    return InjectedDefect(
        "negative_grade", "key", hole, (str(a.loc[row, "sample_id"]),), "negative, not -99"
    )


def _lith_code_typo(c: _Ctx, hole: str) -> InjectedDefect:
    lith = c.t["lithology"]
    rows = lith.index[lith["hole_id"] == hole].tolist()
    row = int(c.rng.choice(rows))
    lith.loc[row, "lith_code"] = str(lith.loc[row, "lith_code"])[::-1] + "X"
    return InjectedDefect("lith_code_typo", "hole", hole, (), "code not in the code list")


def _dip_sign_flip(c: _Ctx, hole: str) -> InjectedDefect:
    s = c.t["survey"]
    row = c.station(hole)
    s.loc[row, "dip"] = abs(float(s.loc[row, "dip"]))
    return InjectedDefect("dip_sign_flip", "hole", hole, (), "dip positive (upwards)")


def _azimuth_reversed(c: _Ctx, hole: str) -> InjectedDefect:
    s = c.t["survey"]
    row = c.station(hole)
    _write_number(s, row, "azimuth", (float(s.loc[row, "azimuth"]) + 180.0) % 360.0, 2)
    return InjectedDefect("azimuth_reversed", "hole", hole, (), "azimuth turned by 180 deg")


def _survey_beyond_hole(c: _Ctx, hole: str) -> InjectedDefect:
    s = c.t["survey"]
    depth = float(c.t["collar"].loc[c.t["collar"]["hole_id"] == hole, "max_depth"].iloc[0])
    last = s[s["hole_id"] == hole].iloc[[-1]].copy()
    last["depth"] = depth + 20.0
    c.t["survey"] = pd.concat([s, last], ignore_index=True)
    return InjectedDefect("survey_beyond_hole", "hole", hole, (), "station 20 m below the hole")


def _density_decimal_slip(c: _Ctx, hole: str) -> InjectedDefect:
    d = c.t["density"]
    rows = d.index[d["hole_id"] == hole].tolist()
    row = int(c.rng.choice(rows))
    d.loc[row, "density_t_m3"] = float(d.loc[row, "density_t_m3"]) * float(c.rng.choice([10, 0.1]))
    return InjectedDefect("density_decimal_slip", "hole", hole, (), "density times 10 or 0.1")


def _recovery_over_100(c: _Ctx, hole: str) -> InjectedDefect:
    r = c.t["recovery"]
    rows = r.index[r["hole_id"] == hole].tolist()
    row = int(c.rng.choice(rows))
    r.loc[row, "recovery_pct"] = 100.0 + float(c.rng.uniform(3.0, 15.0))
    return InjectedDefect("recovery_over_100", "hole", hole, (), "recovery above 100 %")


def _merged_long_sample(c: _Ctx, hole: str) -> InjectedDefect:
    rows = c.assay_rows(hole, runs=4)
    a = c.t["assay"]
    first = rows[0]
    cu = np.mean([float(a.loc[r, "cu_pct"]) for r in rows])
    au = np.mean([float(a.loc[r, "au_ppm"]) for r in rows])
    a.loc[first, ["to_m", "cu_pct", "au_ppm"]] = [
        a.loc[rows[-1], "to_m"],
        f"{cu:.4f}",
        f"{au:.3f}",
    ]
    c.t["assay"] = a.drop(index=rows[1:])
    return InjectedDefect(
        "merged_long_sample", "key", hole, (str(a.loc[first, "sample_id"]),), "four samples as one"
    )


def _hole_id_whitespace(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    a.loc[row, "hole_id"] = hole + " "
    return InjectedDefect("hole_id_whitespace", "hole", hole, (), "trailing space")


def _hole_type_typo(c: _Ctx, hole: str) -> InjectedDefect:
    col = c.t["collar"]
    col.loc[col["hole_id"] == hole, "hole_type"] = "DDH"
    return InjectedDefect("hole_type_typo", "hole", hole, (), "code not in the code list")


def _status_value_conflict(c: _Ctx, hole: str) -> InjectedDefect:
    (row,) = c.assay_rows(hole)
    a = c.t["assay"]
    a.loc[row, "sample_status"] = "NS"
    return InjectedDefect(
        "status_value_conflict",
        "key",
        hole,
        (str(a.loc[row, "sample_id"]),),
        "marked not sampled but carries values",
    )


# --- laboratory level: one batch (or two) each --------------------------------------------------


def _batch_keys(c: _Ctx, batch: str) -> tuple[str, ...]:
    a = c.t["assay"]
    return (batch, *a.loc[a["batch_id"] == batch, "sample_id"].astype(str).tolist())


def _scale_batch(c: _Ctx, batch: str, column: str, factor: float, decimals: int) -> None:
    a = c.t["assay"]
    m = (a["batch_id"] == batch) & (a["sample_status"] == "ASSAYED")
    a.loc[m, column] = a.loc[m, column].map(lambda v: f"{float(v) * factor:.{decimals}f}")


def _batch_cu_in_ppm(c: _Ctx, batch: str) -> InjectedDefect:
    _scale_batch(c, batch, "cu_pct", 10_000.0, 1)
    return InjectedDefect("batch_cu_in_ppm", "key", None, _batch_keys(c, batch), "Cu in ppm")


def _batch_au_in_ppb(c: _Ctx, batch: str) -> InjectedDefect:
    _scale_batch(c, batch, "au_ppm", 1_000.0, 1)
    return InjectedDefect("batch_au_in_ppb", "key", None, _batch_keys(c, batch), "Au in ppb")


def _batch_date_typo(c: _Ctx, batch: str) -> InjectedDefect:
    a = c.t["assay"]
    m = a["batch_id"] == batch
    received = str(a.loc[m, "received_on"].iloc[0])
    reported = str(a.loc[m, "reported_on"].iloc[0])
    year, month, day = reported.split("-")
    if c.rng.random() < 0.5 and int(day) <= 12:
        a.loc[m, "reported_on"] = f"{year}-{day}-{month}"
        detail = "reported month and day exchanged"
    else:
        y, mo, d = received.split("-")
        a.loc[m, "received_on"] = f"{y[:2]}{y[3]}{y[2]}-{mo}-{d}"
        detail = "received year digits exchanged"
    return InjectedDefect("batch_date_typo", "key", None, _batch_keys(c, batch), detail)


def _batch_lab_method_changed(c: _Ctx, batch: str) -> InjectedDefect:
    a = c.t["assay"]
    a.loc[a["batch_id"] == batch, "lab_method"] = "4A-ICP only"
    return InjectedDefect(
        "batch_lab_method_changed", "key", None, _batch_keys(c, batch), "method differs"
    )


def _duplicate_certificate(c: _Ctx, batch: str) -> InjectedDefect:
    a = c.t["assay"]
    batches = sorted(a["batch_id"].unique())
    other = batches[batches.index(batch) + 1]
    a.loc[a["batch_id"] == other, "certificate_no"] = a.loc[
        a["batch_id"] == batch, "certificate_no"
    ].iloc[0]
    return InjectedDefect(
        "duplicate_certificate_no",
        "key",
        None,
        (*_batch_keys(c, batch), *_batch_keys(c, other)),
        "two batches, one certificate",
    )


@dataclass(frozen=True)
class BlindSpec:
    """One defect type of the blind catalogue."""

    name: str
    description: str
    kind: str  # "hole" or "batch"
    inject: Callable[[_Ctx, str], InjectedDefect]
    overlaps: str | None  # the original defect type it resembles, if any
    rule_exists: bool  # a validation rule was written with this kind of defect in mind


CATALOGUE: tuple[BlindSpec, ...] = (
    BlindSpec(
        "swapped_from_to",
        "from and to of one sample exchanged",
        "hole",
        _swapped_from_to,
        "from_ge_to",
        True,
    ),
    BlindSpec(
        "duplicated_assay_row",
        "an assay row copied under a new sample id",
        "hole",
        _duplicated_assay_row,
        "overlapping_interval",
        True,
    ),
    BlindSpec(
        "duplicated_survey_station",
        "a survey station repeated at the same depth",
        "hole",
        _duplicated_survey_station,
        None,
        False,
    ),
    BlindSpec(
        "collar_elevation_feet",
        "collar height entered in feet (the ellipsoidal height of a delivered fix)",
        "hole",
        _collar_elevation_feet,
        "collar_elevation_outlier",
        True,
    ),
    BlindSpec(
        "collar_xy_swapped",
        "collar easting and northing exchanged (the SRGI2013 fix of a delivered collar)",
        "hole",
        _collar_xy_swapped,
        None,
        True,
    ),
    BlindSpec(
        "height_without_geoid",
        "collar orthometric height delivered as the ellipsoidal height (geoid N not added)",
        "hole",
        _height_without_geoid,
        "collar_elevation_outlier",
        False,
    ),
    BlindSpec(
        "cell_decimal_shift",
        "one Cu result times 10 (misplaced decimal)",
        "hole",
        _cell_decimal_shift,
        None,
        False,
    ),
    BlindSpec(
        "negative_grade",
        "one Cu result negative but not a -99 style sentinel",
        "hole",
        _negative_grade,
        "sentinel_value",
        True,
    ),
    BlindSpec(
        "lith_code_typo",
        "a lithology code that is not in the code list",
        "hole",
        _lith_code_typo,
        None,
        False,
    ),
    BlindSpec(
        "dip_sign_flip",
        "dip of one station entered with the wrong sign",
        "hole",
        _dip_sign_flip,
        None,
        True,
    ),
    BlindSpec(
        "azimuth_reversed",
        "azimuth of one station turned by 180 degrees",
        "hole",
        _azimuth_reversed,
        None,
        True,
    ),
    BlindSpec(
        "survey_beyond_hole",
        "a survey station 20 m below the end of the hole",
        "hole",
        _survey_beyond_hole,
        "interval_beyond_depth",
        True,
    ),
    BlindSpec(
        "density_decimal_slip",
        "one density times 10 or 0.1",
        "hole",
        _density_decimal_slip,
        None,
        True,
    ),
    BlindSpec(
        "recovery_over_100",
        "one core run with recovery above 100 %",
        "hole",
        _recovery_over_100,
        None,
        True,
    ),
    BlindSpec(
        "merged_long_sample",
        "four consecutive samples recorded as one 8 m sample",
        "hole",
        _merged_long_sample,
        None,
        True,
    ),
    BlindSpec(
        "hole_id_whitespace",
        "a trailing space on the hole id of one assay row",
        "hole",
        _hole_id_whitespace,
        "orphan_record",
        True,
    ),
    BlindSpec(
        "hole_type_typo",
        "a hole type that is not in the code list",
        "hole",
        _hole_type_typo,
        None,
        False,
    ),
    BlindSpec(
        "status_value_conflict",
        "sample marked not sampled but carrying values",
        "hole",
        _status_value_conflict,
        None,
        False,
    ),
    BlindSpec(
        "batch_cu_in_ppm",
        "one batch with Cu in ppm instead of %",
        "batch",
        _batch_cu_in_ppm,
        None,
        True,
    ),
    BlindSpec(
        "batch_au_in_ppb",
        "one batch with Au in ppb instead of g/t",
        "batch",
        _batch_au_in_ppb,
        None,
        True,
    ),
    BlindSpec(
        "batch_date_typo",
        "a date typo on one batch (digits or month/day exchanged)",
        "batch",
        _batch_date_typo,
        None,
        True,
    ),
    BlindSpec(
        "batch_lab_method_changed",
        "one batch with a different laboratory method",
        "batch",
        _batch_lab_method_changed,
        None,
        False,
    ),
    BlindSpec(
        "duplicate_certificate_no",
        "two batches sharing one certificate number",
        "batch",
        _duplicate_certificate,
        None,
        False,
    ),
)
BY_NAME = {c.name: c for c in CATALOGUE}


def default_counts(n_each: int = 4) -> dict[str, int]:
    """``n_each`` defects of every type (three per batch-level type is plenty for a 120-hole run)."""
    return {c.name: (min(n_each, 3) if c.kind == "batch" else n_each) for c in CATALOGUE}


def inject_blind_defects(
    tables: Tables,
    counts: dict[str, int],
    seed: int,
    undulation: Callable[[float, float], float] | None = None,
) -> list[InjectedDefect]:
    """Mutate ``tables`` in place and return where every defect went.

    ``undulation`` gives the geoid undulation N (m) at an SRGI2013 / UTM easting and northing; the
    ``height_without_geoid`` type needs it.

    Raises ``ValueError`` for an unknown type or when there are not enough holes or batches left
    for one defect each.
    """
    unknown = sorted(set(counts) - set(BY_NAME))
    if unknown:
        raise ValueError(f"unknown blind defect type(s): {unknown}")
    rng = np.random.default_rng(seed)
    # The defects corrupt what the laboratory delivers: one flat row per sample. The store is
    # written again from it at the end (the extra analyses of the samples that remain are kept).
    work: Tables = dict(tables)
    work["assay"] = flatten_originals(tables)
    ctx = _Ctx(work, rng, undulation)
    assay = work["assay"]
    holes_of_batch = assay.groupby("batch_id")["hole_id"].agg(lambda s: sorted(set(s))).to_dict()
    batches = sorted(b for b in holes_of_batch if b)
    batch_pool = [str(b) for b in rng.permutation(batches[3:-4])]
    used_batches: set[str] = set()
    used_holes: set[str] = set()
    found: list[InjectedDefect] = []
    # laboratory-level defects first, so that their holes can be kept out of the hole pool
    for spec in (c for c in CATALOGUE if c.kind == "batch"):
        for _ in range(counts.get(spec.name, 0)):
            batch = next(
                (
                    b
                    for b in batch_pool
                    if b not in used_batches and _free_partner(spec, b, batches, used_batches)
                ),
                None,
            )
            if batch is None:
                raise ValueError(f"not enough batches left for {spec.name}")
            touched = {batch, *_partner(spec, batch, batches)}
            used_batches |= touched
            for b in touched:
                used_holes.update(holes_of_batch[b])
            found.append(spec.inject(ctx, batch))
    pool = [
        str(h)
        for h in rng.permutation(sorted(tables["collar"]["hole_id"].unique()))
        if h not in used_holes
    ]
    for spec in (c for c in CATALOGUE if c.kind == "hole"):
        for _ in range(counts.get(spec.name, 0)):
            if not pool:
                raise ValueError(f"not enough holes left for {spec.name}")
            found.append(spec.inject(ctx, pool.pop(0)))
    rebuilt = rebuild_store(tables, ctx.t["assay"])
    for name, frame in ctx.t.items():
        if name != "assay":
            tables[name] = frame
    tables.update(rebuilt)
    return found


def _partner(spec: BlindSpec, batch: str, batches: list[str]) -> list[str]:
    """The other batch a defect touches (a shared certificate number touches the next batch)."""
    if spec.name != "duplicate_certificate_no":
        return []
    return [batches[batches.index(batch) + 1]]


def _free_partner(spec: BlindSpec, batch: str, batches: list[str], used: set[str]) -> bool:
    return all(p not in used for p in _partner(spec, batch, batches))
