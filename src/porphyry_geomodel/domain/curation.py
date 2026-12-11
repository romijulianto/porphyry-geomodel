"""Database curation as a query register: logged, conservative treatments and open questions.

Validation (``application.validation``) only reports defects. Curation decides how the modelling
extract treats each one, writes every decision to a log and raises a *query* with an owner and a
status, as a database manager does: the raw record is never overwritten and the owner of the data
(survey, laboratory, geologist) is asked.

Two rules bind every treatment:

* a sampled interval keeps the length it was reported with (a sample is never trimmed, clipped,
  stretched or merged), and
* no grade is ever interpolated or filled (a missing or doubtful value stays missing).

Treatments, in order of application:

1. ``drop_duplicate_collar``: keep the first collar record of a hole id.
2. ``provisional_collar_elevation_from_dtm``: the collar RL is checked against the DTM (a surface,
   not neighbouring collars); a departure beyond the threshold is replaced by the DTM value until
   the surveyor answers.
3. ``drop_orphan_record``: child records of a hole without a collar are removed.
4. Interval treatment (assay and lithology): ``swap_reversed_interval`` (same length),
   ``drop_empty_interval``, ``quarantine_interval_beyond_depth`` and
   ``quarantine_overlapping_interval`` (the interval is held out, not edited) and ``gap_retained``
   (logged only).
5. ``rename_duplicate_sample_id``: the later record gets a ``-D<n>`` suffix.
6. Values: ``bdl_to_half_dl`` (a documented convention) and ``sentinel_to_missing``.
7. QA/QC: ``quarantine_failed_batch`` (or ``flag_failed_batch``, per policy),
   ``flag_blank_adjacent`` and ``crm_mislabel``; see ``domain.qaqc_actions``.
8. ``interpolate_disturbed_magnetic_azimuth``: a magnetic station whose total field or field dip
   departs from the reference field beyond the QC limits (magnetite near the tool) keeps its dip
   and gets an azimuth interpolated between the undisturbed stations of the hole; a gyro
   re-survey is requested. ``planned_azimuth_disturbed_survey``: a hole with no undisturbed
   station uses its planned azimuth and is flagged LOW (``domain.survey_qc`` explains why
   interpolation and not quarantine).
9. ``planned_orientation_low_confidence``: a hole without a survey uses its planned orientation and
   its collar carries ``survey_confidence = LOW``, which caps its classification.
10. Exclusion: a hole that still violates integrity (or has neither survey nor plan) is removed from
   the modelling dataset and listed in ``excluded``.
11. The assay store (ADR-0033): when the database carries sample, dispatch and result tables, the
   re-assay results are treated like the originals (below detection, sentinel, failed batch),
   ``failed_batch_reassayed`` and ``blank_adjacent_reassayed`` record the samples a re-assay
   replaces, and ``domain.store_curation.build_store`` applies the priority rule of
   ``domain.assay_store`` to give the best value of each sample and element. The flat assay
   records are then the best-value view of the store, and the change a re-assay makes is listed.
"""

import itertools
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.assay_store import BestValue, ResultType
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Interval,
    LithologyInterval,
    SurveyStation,
    ValueFlag,
)
from porphyry_geomodel.domain.geomagnetic import GeomagneticReference
from porphyry_geomodel.domain.grades import DetectionLimits
from porphyry_geomodel.domain.qaqc_actions import (
    BatchAssessment,
    FailedBatchPolicy,
    QaqcLimits,
    ReassayRequest,
    assess_batches,
    reassay_requests,
)
from porphyry_geomodel.domain.store_curation import (
    ReassayChange,
    build_store,
    treat_extra_results,
)
from porphyry_geomodel.domain.survey_qc import (
    MagneticQcLimits,
    field_departure,
    interpolate_azimuths,
)

_TOL = 1e-6
Terrain = Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.float64]]
LOW_CONFIDENCE = "LOW"


class QueryStatus(StrEnum):
    """Where a query stands."""

    OPEN = "open"  # waiting for the owner; the extract carries the stated provisional treatment
    CLOSED = "closed"  # settled by a documented convention, no answer needed


@dataclass(frozen=True)
class Query:
    """One question raised to the owner of the data, with what the extract does meanwhile."""

    query_id: str
    rule: str
    table: str
    hole_id: str
    key: str
    description: str
    owner: str
    status: QueryStatus
    treatment: str
    raised_on: date | None


# rule -> (owner, status, treatment in the extract)
REGISTER_RULES: dict[str, tuple[str, QueryStatus, str]] = {
    "drop_duplicate_collar": (
        "survey",
        QueryStatus.OPEN,
        "first collar record kept, later one set aside",
    ),
    "provisional_collar_elevation_from_dtm": (
        "survey",
        QueryStatus.OPEN,
        "DTM elevation used until the surveyed RL is confirmed",
    ),
    "drop_orphan_record": ("database_manager", QueryStatus.OPEN, "records held out"),
    "swap_reversed_interval": (
        "project_geologist",
        QueryStatus.OPEN,
        "from and to swapped; interval length unchanged",
    ),
    "drop_empty_interval": ("project_geologist", QueryStatus.OPEN, "zero-length record held out"),
    "quarantine_interval_beyond_depth": (
        "project_geologist",
        QueryStatus.OPEN,
        "interval held out of the extract; its length is not edited",
    ),
    "quarantine_overlapping_interval": (
        "project_geologist",
        QueryStatus.OPEN,
        "both overlapping intervals held out; no length is trimmed",
    ),
    "gap_retained": ("project_geologist", QueryStatus.OPEN, "gap kept; nothing is invented"),
    "rename_duplicate_sample_id": (
        "laboratory",
        QueryStatus.OPEN,
        "later record renamed; the laboratory confirms which interval each result belongs to",
    ),
    "bdl_to_half_dl": (
        "database_manager",
        QueryStatus.CLOSED,
        "below-detection value set to half the detection limit (documented convention)",
    ),
    "sentinel_to_missing": (
        "laboratory",
        QueryStatus.OPEN,
        "sentinel set to missing; no value is substituted",
    ),
    "quarantine_failed_batch": (
        "laboratory",
        QueryStatus.OPEN,
        "values of the batch held out of the extract until the re-assay",
    ),
    "flag_failed_batch": (
        "laboratory",
        QueryStatus.OPEN,
        "values kept and flagged failed_batch; re-assay requested",
    ),
    "failed_batch_reassayed": (
        "laboratory",
        QueryStatus.CLOSED,
        "re-assay accepted: its values replace the failed batch's values in the extract",
    ),
    "blank_adjacent_reassayed": (
        "laboratory",
        QueryStatus.CLOSED,
        "re-assay accepted: its values replace the flagged neighbours' values in the extract",
    ),
    "flag_blank_adjacent": (
        "laboratory",
        QueryStatus.OPEN,
        "neighbours of a contaminated blank flagged; re-assay requested",
    ),
    "crm_mislabel": (
        "laboratory",
        QueryStatus.OPEN,
        "insert excluded from the control series of its labelled CRM",
    ),
    "interpolate_disturbed_magnetic_azimuth": (
        "survey",
        QueryStatus.OPEN,
        "azimuth interpolated between undisturbed stations, dip kept; gyro re-survey requested",
    ),
    "planned_azimuth_disturbed_survey": (
        "survey",
        QueryStatus.OPEN,
        "no undisturbed station: planned azimuth used, survey_confidence LOW; gyro re-survey "
        "requested",
    ),
    "planned_orientation_low_confidence": (
        "survey",
        QueryStatus.OPEN,
        "planned orientation used, straight hole; survey_confidence LOW caps classification",
    ),
}


@dataclass(frozen=True)
class CurationParams:
    """Thresholds and policies of the curation rules."""

    detection_limits: DetectionLimits = field(default_factory=DetectionLimits)
    elevation_threshold_m: float = 10.0
    failed_batch_policy: FailedBatchPolicy = FailedBatchPolicy.QUARANTINE
    qaqc_limits: QaqcLimits = field(default_factory=QaqcLimits)
    extract_version: int = 1
    extract_date: date | None = None  # default: the latest laboratory report date in the data
    magnetic_reference: GeomagneticReference | None = None  # without it no station is checked
    magnetic_qc: MagneticQcLimits = field(default_factory=MagneticQcLimits)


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
class ExtractInfo:
    """Identity of the frozen modelling extract: a version and the data cut-off date."""

    version: int
    extract_date: date | None

    @property
    def label(self) -> str:
        """Name of the extract, e.g. ``BH-extract-2025-02-11-v1``."""
        day = self.extract_date.isoformat() if self.extract_date else "undated"
        return f"BH-extract-{day}-v{self.version}"


@dataclass(frozen=True)
class CurationResult:
    """The curated database, the decision log, the query register and the excluded holes."""

    database: DrillholeDatabase
    actions: tuple[CurationAction, ...]
    excluded: tuple[ExcludedHole, ...]
    n_holes_in: int = 0
    queries: tuple[Query, ...] = ()
    extract: ExtractInfo = ExtractInfo(1, None)
    best_values: tuple[BestValue, ...] = ()  # the value each sample and element contributes
    reassay_changes: tuple[ReassayChange, ...] = ()  # what the accepted re-assays change

    def counts_by_rule(self) -> dict[str, int]:
        """Number of logged actions per rule."""
        return dict(Counter(a.rule for a in self.actions))

    def queries_by_status(self) -> dict[str, int]:
        """Number of queries per status."""
        return dict(Counter(q.status.value for q in self.queries))

    def queries_by_owner(self) -> dict[str, int]:
        """Number of queries per owner."""
        return dict(Counter(q.owner for q in self.queries))

    @property
    def low_confidence_holes(self) -> frozenset[str]:
        """Holes whose orientation is the plan, not a survey."""
        return low_confidence_holes(self.database)


def low_confidence_holes(database: DrillholeDatabase) -> frozenset[str]:
    """Holes that estimation and classification must treat as low confidence (planned survey)."""
    return frozenset(c.hole_id for c in database.collars if c.survey_confidence == LOW_CONFIDENCE)


def register_queries(
    actions: tuple[CurationAction, ...], raised_on: date | None
) -> tuple[Query, ...]:
    """One query per logged action, numbered in order, with owner, status and treatment."""
    out: list[Query] = []
    for n, a in enumerate(actions, start=1):
        owner, status, treatment = REGISTER_RULES.get(
            a.rule, ("database_manager", QueryStatus.OPEN, "see log")
        )
        out.append(
            Query(
                f"Q{n:04d}",
                a.rule,
                a.table,
                a.hole_id,
                a.key,
                a.detail,
                owner,
                status,
                treatment,
                raised_on,
            )
        )
    return tuple(out)


def curate_database(
    database: DrillholeDatabase, params: CurationParams, terrain: Terrain | None = None
) -> CurationResult:
    """Apply every curation rule and return the extract, its log and its query register.

    ``terrain`` returns the DTM level (RL) at plan positions; without it the collar elevations are
    not checked (there is nothing to check them against).
    """
    log: list[CurationAction] = []
    n_in = len({c.hole_id for c in database.collars})
    collars = _drop_duplicate_collars(database.collars, log)
    collars = _check_elevations(collars, params, terrain, log)
    depth = {c.hole_id: c.max_depth for c in collars}
    surveys = _drop_orphans("survey", database.surveys, depth, log)
    assays = _drop_orphans("assay", database.assays, depth, log)
    liths = _drop_orphans("lithology", database.lithologies, depth, log)
    assays = _repair_intervals("assay", assays, depth, log)
    liths = _repair_intervals("lithology", liths, depth, log)
    assays = _rename_duplicate_sample_ids(assays, database, log)
    assays = tuple(_repair_values(a, params.detection_limits, log) for a in assays)
    reported = {a.sample_id: a for a in assays}
    checked = replace(database, assays=assays)
    assessment = assess_batches(checked, params.qaqc_limits)
    requests = reassay_requests(checked, assessment, params.qaqc_limits)
    dl = params.detection_limits
    extra = treat_extra_results(
        database.results,
        frozenset(assessment.failed_batches),
        params.failed_batch_policy,
        {"cu": dl.cu_pct, "au": dl.au_ppm},
    )
    log.extend(CurationAction(*n) for n in extra.notes)
    assays = _apply_qaqc(checked, params, log, assessment, requests, extra.covered)
    collars, surveys = _disturbed_magnetic_stations(collars, surveys, params, log)
    collars, surveys = _planned_orientation(collars, surveys, log)
    curated = replace(database, collars=collars, surveys=surveys, assays=assays, lithologies=liths)
    curated = _prune_dependents(curated)
    best: tuple[BestValue, ...] = ()
    changes: tuple[ReassayChange, ...] = ()
    if database.results:
        originals = {
            r.result_id: r for r in database.results if r.result_type is ResultType.ORIGINAL
        }
        outcome = build_store(
            curated.assays,
            reported,
            originals,
            database.dispatches,
            extra,
            {r.sample_id: r.reason for r in requests},
        )
        curated = replace(
            curated,
            assays=outcome.assays,
            samples=outcome.samples,
            dispatches=outcome.dispatches,
            results=outcome.results,
        )
        best, changes = outcome.best, outcome.changes
    excluded = _find_excluded(curated)
    curated = _remove_holes(curated, {e.hole_id for e in excluded})
    kept_ids = {a.sample_id for a in curated.assays}
    best = tuple(b for b in best if b.sample_id in kept_ids)
    changes = tuple(c for c in changes if c.sample_id in kept_ids)
    extract = ExtractInfo(params.extract_version, params.extract_date or _data_cutoff(database))
    actions = tuple(log)
    return CurationResult(
        curated,
        actions,
        excluded,
        n_holes_in=n_in,
        queries=register_queries(actions, extract.extract_date),
        extract=extract,
        best_values=best,
        reassay_changes=changes,
    )


def _data_cutoff(database: DrillholeDatabase) -> date | None:
    """Latest laboratory report date (else latest drilling date): the extract's cut-off."""
    reported = [a.reported_on for a in database.assays if a.reported_on]
    if reported:
        return max(reported)
    drilled = [c.drilled_on for c in database.collars if c.drilled_on]
    return max(drilled) if drilled else None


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


def _check_elevations(
    collars: tuple[Collar, ...],
    params: CurationParams,
    terrain: Terrain | None,
    log: list[CurationAction],
) -> tuple[Collar, ...]:
    """Compare every collar RL with the DTM; a large departure is set to the DTM provisionally."""
    if terrain is None or not collars:
        return collars
    x = np.array([c.x for c in collars])
    y = np.array([c.y for c in collars])
    dtm = np.asarray(terrain(x, y), dtype=float)
    out: list[Collar] = []
    for c, level in zip(collars, dtm, strict=True):
        departure = c.z - float(level)
        if abs(departure) > params.elevation_threshold_m:
            log.append(
                CurationAction(
                    "provisional_collar_elevation_from_dtm",
                    "collar",
                    c.hole_id,
                    c.hole_id,
                    f"RL {c.z:.2f} departs {departure:+.2f} m from the DTM; "
                    f"DTM level {float(level):.2f} used provisionally",
                )
            )
            c = replace(c, z=round(float(level), 2))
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
    """Order, validity and overlap treatment; an interval is held out, never edited in length."""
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
        if rec.to_m - rec.from_m <= _TOL:
            note("drop_empty_interval", rec, "zero or negative length: held out")
            current[i] = None
        elif rec.from_m < -_TOL or rec.to_m > limit + _TOL:
            note(
                "quarantine_interval_beyond_depth",
                rec,
                f"{rec.from_m:g}-{rec.to_m:g} lies beyond hole depth {limit:g}: held out, "
                "length not edited",
            )
            current[i] = None
        else:
            current[i] = rec
    by_hole: dict[str, list[int]] = {}
    for i, kept in current.items():
        if kept is not None:
            by_hole.setdefault(kept.hole_id, []).append(i)
    held: set[int] = set()
    for indices in by_hole.values():
        indices.sort(key=lambda i: (current[i].from_m, current[i].to_m, i))  # type: ignore[union-attr]
        for first, second in itertools.pairwise(indices):
            a, b = current[first], current[second]
            assert a is not None
            assert b is not None
            if b.from_m < a.to_m - _TOL:
                note(
                    "quarantine_overlapping_interval",
                    a,
                    f"{a.from_m:g}-{a.to_m:g} overlaps {key(b)} ({b.from_m:g}-{b.to_m:g}): "
                    "both held out, no length trimmed",
                )
                held.update((first, second))
    for i in sorted(held):
        current[i] = None
    for indices in by_hole.values():
        alive = [i for i in indices if current[i] is not None]
        for first, second in itertools.pairwise(alive):
            a, b = current[first], current[second]
            assert a is not None
            assert b is not None
            if b.from_m > a.to_m + _TOL:
                note(
                    "gap_retained",
                    b,
                    f"gap of {b.from_m - a.to_m:.2f} m before {b.from_m:g}: "
                    "not filled, no grade invented",
                )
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


def _apply_qaqc(
    database: DrillholeDatabase,
    params: CurationParams,
    log: list[CurationAction],
    assessment: BatchAssessment,
    requests: tuple[ReassayRequest, ...],
    covered: frozenset[str] = frozenset(),
) -> tuple[Assay, ...]:
    """Failed batches, blank neighbours and CRM mislabels act on the extract (see module doc).

    ``covered`` holds the samples whose accepted re-assay supplies the extract value (the
    best-value step of ``domain.store_curation``): a batch or a blank whose samples are all
    covered is logged as re-assayed (a closed query), the others stay open.
    """
    failed = set(assessment.failed_batches)
    quarantine = params.failed_batch_policy is FailedBatchPolicy.QUARANTINE
    adjacent = {r.sample_id: r for r in requests if r.reason == "blank_adjacent"}
    out: list[Assay] = []
    for a in database.assays:
        if a.sample_status == "ASSAYED" and a.batch_id in failed:
            a = replace(a, qc_status="failed_batch")
            if quarantine:
                a = replace(
                    a,
                    cu_pct=None,
                    au_ppm=None,
                    cu_flag=ValueFlag.QUARANTINED,
                    au_flag=ValueFlag.QUARANTINED,
                )
        elif a.sample_id in adjacent:
            a = replace(a, qc_status="blank_adjacent")
        out.append(a)
    for batch in assessment.failed_batches:
        rows = [a for a in database.assays if a.batch_id == batch and a.sample_status == "ASSAYED"]
        if not rows:  # a re-assay batch: logged with the other extra results
            continue
        metres = sum(a.to_m - a.from_m for a in rows)
        done = sum(a.sample_id in covered for a in rows)
        if done == len(rows):
            rule = "failed_batch_reassayed"
            tail = f"all {done} re-assayed and accepted; the re-assay values enter the extract"
        else:
            rule = "quarantine_failed_batch" if quarantine else "flag_failed_batch"
            tail = f"{done} of {len(rows)} re-assayed; re-assay requested"
        log.append(
            CurationAction(
                rule,
                "assay",
                "",
                batch,
                f"batch {batch} failed its CRM control: {len(rows)} routine samples, "
                f"{metres:.0f} m; {tail}",
            )
        )
    by_blank = {q.sample_id: q for q in database.qc_samples}
    for blank_id in assessment.contaminated_blanks:
        near = [r.sample_id for r in adjacent.values() if r.detail.endswith(blank_id)]
        n = len(near)
        done = sum(s in covered for s in near)
        rule = "blank_adjacent_reassayed" if n and done == n else "flag_blank_adjacent"
        log.append(
            CurationAction(
                rule,
                "qc",
                "",
                blank_id,
                f"blank {blank_id} (batch {by_blank[blank_id].batch_id}) above its action limit: "
                f"{n} neighbouring routine samples flagged for re-assay"
                + (f", {done} re-assayed" if done else ""),
            )
        )
    for m in assessment.mislabels:
        log.append(
            CurationAction(
                "crm_mislabel",
                "qc",
                "",
                m.sample_id,
                f"labelled {m.labelled_as} but the results match {m.matches}",
            )
        )
    return tuple(out)


def _is_disturbed(s: SurveyStation, params: CurationParams) -> tuple[bool, str]:
    """Whether a magnetic station departs from the reference field, and by how much."""
    if s.north_ref_raw != "MAG" or params.magnetic_reference is None or s.survey_date is None:
        return False, ""
    reference = params.magnetic_reference.at(s.survey_date)
    d = field_departure(s.mag_field_nt, s.mag_dip_deg, reference, params.magnetic_qc)
    if d.total_field_nt is None or d.dip_deg is None:
        return d.disturbed, "no total field or dip reported"
    return d.disturbed, (
        f"total field {d.total_field_nt:+.0f} nT, dip {d.dip_deg:+.2f} deg against WMM "
        f"({reference.total_field_nt:.0f} nT, {reference.inclination_deg:.2f} deg)"
    )


def _disturbed_magnetic_stations(
    collars: tuple[Collar, ...],
    surveys: tuple[SurveyStation, ...],
    params: CurationParams,
    log: list[CurationAction],
) -> tuple[tuple[Collar, ...], tuple[SurveyStation, ...]]:
    """Interpolate the azimuth of disturbed magnetic stations; plan fallback when none is good.

    The dip comes from the accelerometers and is not affected by magnetite: it is kept.
    """
    if params.magnetic_reference is None:
        return collars, surveys
    plan = {c.hole_id: c for c in collars}
    by_hole: dict[str, list[SurveyStation]] = {}
    for s in surveys:
        by_hole.setdefault(s.hole_id, []).append(s)
    low: set[str] = set()
    out: list[SurveyStation] = []
    for hole, stations in by_hole.items():
        stations = sorted(stations, key=lambda s: s.depth)
        checks = [_is_disturbed(s, params) for s in stations]
        if not any(bad for bad, _ in checks):
            out += stations
            continue
        filled = interpolate_azimuths(
            [s.depth for s in stations], [s.azimuth for s in stations], [not b for b, _ in checks]
        )
        collar = plan.get(hole)
        if filled is None and (collar is None or collar.plan_azimuth is None):
            out += stations  # nothing to fall back on: the exclusion step decides
            continue
        for s, (bad, why), new in zip(
            stations, checks, filled or [0.0] * len(stations), strict=True
        ):
            if not bad:
                out.append(s)
                continue
            key = f"{hole}@{s.depth:g}"
            if filled is None and collar is not None and collar.plan_azimuth is not None:
                out.append(replace(s, azimuth=collar.plan_azimuth, source="azimuth_planned"))
                log.append(
                    CurationAction(
                        "planned_azimuth_disturbed_survey",
                        "survey",
                        hole,
                        key,
                        f"{why}; no undisturbed station, planned azimuth "
                        f"{collar.plan_azimuth:g} used",
                    )
                )
                low.add(hole)
                continue
            out.append(replace(s, azimuth=new, source="azimuth_interpolated"))
            log.append(
                CurationAction(
                    "interpolate_disturbed_magnetic_azimuth",
                    "survey",
                    hole,
                    key,
                    f"{why}; reading {s.azimuth:.2f} replaced by {new:.2f} (mine grid)",
                )
            )
    new_collars = tuple(
        replace(c, survey_confidence=LOW_CONFIDENCE) if c.hole_id in low else c for c in collars
    )
    return new_collars, tuple(out)


def _planned_orientation(
    collars: tuple[Collar, ...], surveys: tuple[SurveyStation, ...], log: list[CurationAction]
) -> tuple[tuple[Collar, ...], tuple[SurveyStation, ...]]:
    """A hole without a survey gets its planned orientation as a single station, flagged LOW."""
    surveyed = {s.hole_id for s in surveys}
    new_surveys = list(surveys)
    out: list[Collar] = []
    for c in collars:
        if c.hole_id not in surveyed and c.plan_azimuth is not None and c.plan_dip is not None:
            new_surveys.append(SurveyStation(c.hole_id, 0.0, c.plan_azimuth, c.plan_dip, "planned"))
            c = replace(c, survey_confidence=LOW_CONFIDENCE)
            log.append(
                CurationAction(
                    "planned_orientation_low_confidence",
                    "survey",
                    c.hole_id,
                    c.hole_id,
                    f"no survey: planned azimuth {c.plan_azimuth:g}, dip {c.plan_dip:g} used as a "
                    "straight hole; survey_confidence LOW",
                )
            )
        out.append(c)
    return tuple(out), tuple(new_surveys)


def _prune_dependents(database: DrillholeDatabase) -> DrillholeDatabase:
    """Keep sequential Cu and multi-element rows only for samples that are in the extract.

    Samples whose batch was held out are dropped too (their copper belongs to the same run).
    """
    usable = {
        a.sample_id
        for a in database.assays
        if a.qc_status != "failed_batch" or a.cu_pct is not None
    }
    present = {a.sample_id for a in database.assays}
    return replace(
        database,
        sequential_cu=tuple(x for x in database.sequential_cu if x.sample_id in usable),
        multi_element=tuple(x for x in database.multi_element if x.sample_id in present),
    )


def _find_excluded(database: DrillholeDatabase) -> tuple[ExcludedHole, ...]:
    surveyed = {s.hole_id for s in database.surveys}
    excluded = [
        ExcludedHole(
            c.hole_id, "missing survey and no planned orientation: cannot be located in 3D"
        )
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
    kept_ids = {a.sample_id for a in database.assays if a.hole_id not in hole_ids}
    kept_samples = {s.sample_id for s in database.samples if s.hole_id not in hole_ids}
    return replace(
        database,
        collars=tuple(c for c in database.collars if c.hole_id not in hole_ids),
        surveys=tuple(s for s in database.surveys if s.hole_id not in hole_ids),
        assays=tuple(a for a in database.assays if a.hole_id not in hole_ids),
        lithologies=tuple(x for x in database.lithologies if x.hole_id not in hole_ids),
        alterations=tuple(x for x in database.alterations if x.hole_id not in hole_ids),
        core_runs=tuple(x for x in database.core_runs if x.hole_id not in hole_ids),
        densities=tuple(x for x in database.densities if x.hole_id not in hole_ids),
        sequential_cu=tuple(x for x in database.sequential_cu if x.sample_id in kept_ids),
        multi_element=tuple(x for x in database.multi_element if x.sample_id in kept_ids),
        samples=tuple(x for x in database.samples if x.hole_id not in hole_ids),
        dispatches=tuple(x for x in database.dispatches if x.sample_id in kept_samples),
        results=tuple(x for x in database.results if x.sample_id in kept_samples),
    )
