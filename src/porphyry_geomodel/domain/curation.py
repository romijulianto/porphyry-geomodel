"""Database curation: explicit, logged repairs and exclusions before modelling.

Validation (``application.validation``) only reports defects. Curation decides what to do with
each one and writes every decision to a log, so a reviewer can see exactly how the modelling
dataset differs from the raw one. The rules are deterministic, idempotent and conservative: a
value is repaired only when the correct value follows from the data themselves, otherwise the
record (or, for a hole that cannot be located in 3D, the whole hole) is excluded and listed.

Rules, in order of application:

1. ``drop_duplicate_collar``: keep the first collar record of a hole id.
2. ``repair_collar_elevation``: an elevation that departs from a robust plane through its
   neighbouring collars by more than the threshold is replaced by the plane value.
3. ``drop_orphan_record``: child records of a hole without a collar are removed.
4. Interval repair (assay and lithology): ``swap_reversed_interval`` (``from > to``),
   ``drop_empty_interval`` (``from == to``), ``clip_to_hole_depth``, ``trim_overlap`` (the earlier
   interval ends where the next one starts) and ``gap_retained`` (logged only; no sample or grade
   is invented).
5. ``rename_duplicate_sample_id``: the later record gets a ``-D<n>`` suffix.
6. Grade values: ``bdl_to_half_dl`` (below-detection strings become half the detection limit,
   flag kept) and ``sentinel_to_missing`` (-99 and similar become missing).
7. Exclusion: a hole without a survey, or one that still violates integrity, is removed from
   the modelling dataset and listed in ``excluded``.
"""

from collections import Counter
from dataclasses import dataclass, field, replace

import numpy as np

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Interval,
    LithologyInterval,
    SurveyStation,
    ValueFlag,
)
from porphyry_geomodel.domain.geometry import plane_fit_residuals
from porphyry_geomodel.domain.grades import DetectionLimits

_TOL = 1e-6


@dataclass(frozen=True)
class CurationParams:
    """Thresholds of the curation rules."""

    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)
    elevation_threshold_m: float = 25.0
    elevation_neighbours: int = 10


@dataclass(frozen=True)
class CurationAction:
    """One logged decision about one record."""

    rule: str
    table: str
    hole_id: str
    key: str
    detail: str


@dataclass(frozen=True)
class ExcludedHole:
    """A hole removed from the modelling dataset, with the reason."""

    hole_id: str
    reason: str


@dataclass(frozen=True)
class CurationResult:
    """The curated database, the decision log and the excluded holes."""

    database: DrillholeDatabase
    actions: tuple[CurationAction, ...]
    excluded: tuple[ExcludedHole, ...]
    n_holes_in: int = 0

    def counts_by_rule(self) -> dict[str, int]:
        """Number of logged actions per rule."""
        return dict(Counter(a.rule for a in self.actions))


def curate_database(database: DrillholeDatabase, params: CurationParams) -> CurationResult:
    """Apply every curation rule and return the curated database with its log."""
    log: list[CurationAction] = []
    n_in = len({c.hole_id for c in database.collars})
    collars = _drop_duplicate_collars(database.collars, log)
    collars = _repair_elevations(collars, params, log)
    depth = {c.hole_id: c.max_depth for c in collars}
    surveys = _drop_orphans("survey", database.surveys, depth, log)
    assays = _drop_orphans("assay", database.assays, depth, log)
    liths = _drop_orphans("lithology", database.lithologies, depth, log)
    assays = _repair_intervals("assay", assays, depth, log)
    liths = _repair_intervals("lithology", liths, depth, log)
    assays = _rename_duplicate_sample_ids(assays, database, log)
    assays = tuple(_repair_values(a, params.detection_limits, log) for a in assays)
    curated = replace(database, collars=collars, surveys=surveys, assays=assays, lithologies=liths)
    excluded = _find_excluded(curated)
    curated = _remove_holes(curated, {e.hole_id for e in excluded})
    return CurationResult(curated, tuple(log), excluded, n_holes_in=n_in)


def _drop_duplicate_collars(
    collars: tuple[Collar, ...], log: list[CurationAction]
) -> tuple[Collar, ...]:
    seen: set[str] = set()
    kept: list[Collar] = []
    for c in collars:
        if c.hole_id in seen:
            log.append(
                CurationAction(
                    "drop_duplicate_collar",
                    "collar",
                    c.hole_id,
                    c.hole_id,
                    f"later record at ({c.x:.2f}, {c.y:.2f}, {c.z:.2f}) dropped; first record kept",
                )
            )
            continue
        seen.add(c.hole_id)
        kept.append(c)
    return tuple(kept)


def _repair_elevations(
    collars: tuple[Collar, ...], params: CurationParams, log: list[CurationAction]
) -> tuple[Collar, ...]:
    if len(collars) < 5:
        return collars
    xy = np.array([[c.x, c.y] for c in collars])
    z = np.array([c.z for c in collars])
    residuals = plane_fit_residuals(xy, z, params.elevation_neighbours)
    out: list[Collar] = []
    for c, r in zip(collars, residuals, strict=True):
        if abs(r) > params.elevation_threshold_m:
            fixed = float(c.z - r)
            log.append(
                CurationAction(
                    "repair_collar_elevation",
                    "collar",
                    c.hole_id,
                    c.hole_id,
                    f"RL {c.z:.2f} departs {r:+.2f} m from neighbouring collars; "
                    f"set to {fixed:.2f}",
                )
            )
            c = replace(c, z=fixed)
        out.append(c)
    return tuple(out)


def _drop_orphans[T: (SurveyStation, Assay, LithologyInterval)](
    table: str, records: tuple[T, ...], depth: dict[str, float], log: list[CurationAction]
) -> tuple[T, ...]:
    kept = tuple(r for r in records if r.hole_id in depth)
    dropped = Counter(r.hole_id for r in records if r.hole_id not in depth)
    for hole_id, n in sorted(dropped.items()):
        log.append(
            CurationAction(
                "drop_orphan_record", table, hole_id, hole_id, f"{n} record(s) without a collar"
            )
        )
    return kept


def _repair_intervals[T: (Assay, LithologyInterval)](
    table: str, records: tuple[T, ...], depth: dict[str, float], log: list[CurationAction]
) -> tuple[T, ...]:
    current: dict[int, T | None] = dict(enumerate(records))

    def key(rec: Interval) -> str:
        return getattr(rec, "sample_id", None) or f"{rec.from_m:g}-{rec.to_m:g}"

    def note(rule: str, rec: Interval, detail: str) -> None:
        log.append(CurationAction(rule, table, rec.hole_id, key(rec), detail))

    for i, rec in enumerate(records):
        limit = depth[rec.hole_id]
        if rec.from_m > rec.to_m:
            note("swap_reversed_interval", rec, f"from {rec.from_m:g} > to {rec.to_m:g}: swapped")
            rec = replace(rec, from_m=rec.to_m, to_m=rec.from_m)
        if rec.from_m < -_TOL or rec.to_m > limit + _TOL:
            clipped = replace(rec, from_m=max(rec.from_m, 0.0), to_m=min(rec.to_m, limit))
            note(
                "clip_to_hole_depth",
                rec,
                f"{rec.from_m:g}-{rec.to_m:g} beyond hole depth {limit:g}: "
                f"{clipped.from_m:g}-{clipped.to_m:g}",
            )
            rec = clipped
        if rec.to_m - rec.from_m <= _TOL:
            note("drop_empty_interval", rec, "zero or negative length after repair: dropped")
            current[i] = None
        else:
            current[i] = rec
    by_hole: dict[str, list[int]] = {}
    for i, kept in current.items():
        if kept is not None:
            by_hole.setdefault(kept.hole_id, []).append(i)
    for indices in by_hole.values():
        indices.sort(key=lambda i: (current[i].from_m, current[i].to_m, i))  # type: ignore[union-attr]
        prev = indices[0]
        for i in indices[1:]:
            a, b = current[prev], current[i]
            assert a is not None
            assert b is not None
            if b.from_m < a.to_m - _TOL:
                if b.from_m <= a.from_m + _TOL:
                    note("drop_empty_interval", b, f"fully overlapped by {key(a)}: dropped")
                    current[i] = None
                    continue
                note(
                    "trim_overlap",
                    a,
                    f"{a.from_m:g}-{a.to_m:g} overlaps the next interval; ends at {b.from_m:g}",
                )
                current[prev] = replace(a, to_m=b.from_m)
            elif b.from_m > a.to_m + _TOL:
                note(
                    "gap_retained",
                    b,
                    f"gap of {b.from_m - a.to_m:.2f} m before {b.from_m:g}: "
                    "not filled, no grade invented",
                )
            prev = i
    return tuple(r for _, r in sorted(current.items()) if r is not None)


def _rename_duplicate_sample_ids(
    assays: tuple[Assay, ...], original: DrillholeDatabase, log: list[CurationAction]
) -> tuple[Assay, ...]:
    used: set[str] = {q.sample_id for q in original.qc_samples}
    out: list[Assay] = []
    for a in assays:
        if a.sample_id in used:
            n = 1
            while f"{a.sample_id}-D{n}" in used:
                n += 1
            new_id = f"{a.sample_id}-D{n}"
            log.append(
                CurationAction(
                    "rename_duplicate_sample_id",
                    "assay",
                    a.hole_id,
                    a.sample_id,
                    f"sample id already used; later record renamed {new_id}",
                )
            )
            a = replace(a, sample_id=new_id)
        used.add(a.sample_id)
        out.append(a)
    return tuple(out)


def _repair_values(a: Assay, limits: DetectionLimits, log: list[CurationAction]) -> Assay:
    changes: dict[str, object] = {}
    for element, value, flag, dl in (
        ("cu", a.cu_pct, a.cu_flag, limits.cu_pct),
        ("au", a.au_ppm, a.au_flag, limits.au_ppm),
    ):
        col = "cu_pct" if element == "cu" else "au_ppm"
        flag_col = f"{element}_flag"
        if flag is ValueFlag.BELOW_DETECTION and value != dl / 2.0:
            changes[col] = dl / 2.0
            log.append(
                CurationAction(
                    "bdl_to_half_dl",
                    "assay",
                    a.hole_id,
                    a.sample_id,
                    f"{col}: below-detection string set to half the detection limit {dl / 2.0:g}",
                )
            )
        elif flag is ValueFlag.SENTINEL:
            changes[col] = None
            changes[flag_col] = ValueFlag.MISSING
            log.append(
                CurationAction(
                    "sentinel_to_missing",
                    "assay",
                    a.hole_id,
                    a.sample_id,
                    f"{col}: sentinel value set to missing",
                )
            )
    return replace(a, **changes) if changes else a  # type: ignore[arg-type]


def _find_excluded(database: DrillholeDatabase) -> tuple[ExcludedHole, ...]:
    surveyed = {s.hole_id for s in database.surveys}
    excluded = [
        ExcludedHole(c.hole_id, "missing survey: the hole cannot be located in 3D")
        for c in database.collars
        if c.hole_id not in surveyed
    ]
    skip = {e.hole_id for e in excluded}
    remaining = _remove_holes(database, skip)
    _, rejected = remaining.build_drillholes()
    excluded += [ExcludedHole(h, f"integrity: {why}") for h, why in sorted(rejected.items())]
    return tuple(excluded)


def _remove_holes(database: DrillholeDatabase, hole_ids: set[str]) -> DrillholeDatabase:
    if not hole_ids:
        return database
    return replace(
        database,
        collars=tuple(c for c in database.collars if c.hole_id not in hole_ids),
        surveys=tuple(s for s in database.surveys if s.hole_id not in hole_ids),
        assays=tuple(a for a in database.assays if a.hole_id not in hole_ids),
        lithologies=tuple(x for x in database.lithologies if x.hole_id not in hole_ids),
    )
