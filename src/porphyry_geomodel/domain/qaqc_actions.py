"""QA/QC that acts: failed batches, contaminated blanks, CRM mislabels, re-assay and impact.

Pure functions over the database records. ``ReviewQaqc`` (the report), ``CurateDatabase`` (the
modelling extract) and the tests all use this one assessment, so a batch that fails the review is
exactly the batch that is handled in the extract.

A *failed batch* is a batch with a CRM result beyond the failure limit, or the second of two
consecutive warnings on the same side. Because a laboratory bias is a property of the batch, every
routine sample of a failed batch is suspect, not only the CRM. A *contaminated blank* is a blank
above its action limit; carry-over affects the samples processed next to it, so those are checked.
A CRM insert whose value matches another CRM, not the one it is labelled as, is a *mislabel*: a
labelling error that must not condemn the batch.
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay
from porphyry_geomodel.domain.qaqc import (
    QcStatus,
    blank_exceeds,
    flag_series,
    z_score,
)
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType

ELEMENTS = ("cu_pct", "au_ppm")
FAILING = (QcStatus.FAILURE, QcStatus.CONSECUTIVE_WARNING)


class FailedBatchPolicy(StrEnum):
    """How the routine assays of a failed batch enter the modelling extract."""

    QUARANTINE = "quarantine"  # values held out (flag ``quarantined``) until the re-assay
    INCLUDE_FLAGGED = "include_flagged"  # values kept, batch flagged ``failed_batch``


@dataclass(frozen=True)
class QaqcLimits:
    """Control limits shared by the review and the extract."""

    warn_sd: float = 2.0
    fail_sd: float = 3.0
    mislabel_sd: float = 3.0  # a result within this many SDs of another CRM is a mislabel
    blank_multiplier: float = 5.0
    cu_dl: float = 0.001
    au_dl: float = 0.005
    adjacent_samples: int = 2  # routine samples checked after a contaminated blank


@dataclass(frozen=True)
class CrmEvaluation:
    """One CRM insert against its labelled CRM, for one element."""

    sample_id: str
    batch_id: str
    crm_id: str
    element: str
    measured: float
    certified: float
    z: float
    status: QcStatus
    run_index: int
    matches_crm: str | None = None  # set for a mislabel: the CRM the value really matches


@dataclass(frozen=True)
class Mislabel:
    """A CRM insert whose results match another CRM."""

    sample_id: str
    batch_id: str
    labelled_as: str
    matches: str


@dataclass(frozen=True)
class ReassayRequest:
    """One routine sample the laboratory is asked to assay again."""

    sample_id: str
    hole_id: str
    from_m: float
    to_m: float
    batch_id: str
    reason: str  # ``failed_batch`` or ``blank_adjacent``
    detail: str


@dataclass(frozen=True)
class BatchImpact:
    """What a failed batch does to the data if it is used as reported."""

    batch_id: str
    n_samples: int
    metres: float
    holes: tuple[str, ...]
    mean_cu_pct: float
    mean_au_ppm: float
    cu_bias_pct: float  # mean CRM bias of the batch, % of the certified value
    au_bias_pct: float
    cu_metal_pct_m: float  # sum of length x grade as reported
    cu_overstated_pct_m: float  # part of it that the bias explains
    share_of_metres_pct: float


@dataclass(frozen=True)
class BatchAssessment:
    """The outcome of the CRM, blank and mislabel checks."""

    crm_evaluations: tuple[CrmEvaluation, ...]
    failed_batches: tuple[str, ...]
    mislabels: tuple[Mislabel, ...]
    contaminated_blanks: tuple[str, ...]


def evaluate_crms(
    qc_samples: tuple[QcSample, ...], crms: tuple[Crm, ...], limits: QaqcLimits
) -> tuple[list[CrmEvaluation], list[Mislabel]]:
    """Z-scores and control status of every CRM insert, with mislabels set aside first.

    A mislabelled insert is evaluated against the CRM it really is (status ``MISLABEL``) and
    is left out of the control series of its labelled CRM.
    """
    by_id = {c.crm_id: c for c in crms}
    inserts = sorted(
        (q for q in qc_samples if q.qc_type is QcType.CRM and q.crm_id in by_id),
        key=lambda q: (q.batch_id, q.sample_id),
    )
    mislabels: dict[str, Mislabel] = {}
    for q in inserts:
        match = _matching_crm(q, by_id, limits)
        if match is not None:
            mislabels[q.sample_id] = Mislabel(q.sample_id, q.batch_id, str(q.crm_id), match)
    out: list[CrmEvaluation] = []
    for element in ELEMENTS:
        for crm_id in sorted({str(q.crm_id) for q in inserts}):
            cert, sd = _certified(by_id[crm_id], element)
            series = [
                (q, v)
                for q in inserts
                if q.crm_id == crm_id and q.sample_id not in mislabels
                for v in [_value(q, element)]
                if v is not None
            ]
            zs = [z_score(v, cert, sd) for _, v in series]
            flags = flag_series(zs, limits.warn_sd, limits.fail_sd)
            out += [
                CrmEvaluation(q.sample_id, q.batch_id, crm_id, element, v, cert, z, s, i)
                for i, ((q, v), z, s) in enumerate(zip(series, zs, flags, strict=True))
            ]
    for m in mislabels.values():
        q = next(x for x in inserts if x.sample_id == m.sample_id)
        for element in ELEMENTS:
            value = _value(q, element)
            if value is None:
                continue
            cert, sd = _certified(by_id[m.labelled_as], element)
            out.append(
                CrmEvaluation(
                    q.sample_id,
                    q.batch_id,
                    m.labelled_as,
                    element,
                    float(value),
                    cert,
                    z_score(float(value), cert, sd),
                    QcStatus.MISLABEL,
                    -1,
                    m.matches,
                )
            )
    return out, sorted(mislabels.values(), key=lambda m: m.sample_id)


def _value(q: QcSample, element: str) -> float | None:
    return q.cu_pct if element == "cu_pct" else q.au_ppm


def _certified(crm: Crm, element: str) -> tuple[float, float]:
    return (crm.cu_cert, crm.cu_sd) if element == "cu_pct" else (crm.au_cert, crm.au_sd)


def _matching_crm(q: QcSample, crms: dict[str, Crm], limits: QaqcLimits) -> str | None:
    """Another CRM that explains the insert in every element, when the labelled one does not."""
    values = {e: _value(q, e) for e in ELEMENTS}
    if any(v is None for v in values.values()):
        return None
    zs = {
        e: z_score(float(values[e]), *_certified(crms[str(q.crm_id)], e))  # type: ignore[arg-type]
        for e in ELEMENTS
    }
    if all(abs(z) <= limits.fail_sd for z in zs.values()):
        return None  # consistent with its own label
    candidates = [
        other
        for other, crm in sorted(crms.items())
        if other != q.crm_id
        and all(
            abs(z_score(float(values[e]), *_certified(crm, e))) <= limits.mislabel_sd  # type: ignore[arg-type]
            for e in ELEMENTS
        )
    ]
    return candidates[0] if len(candidates) == 1 else None


def assess_batches(db: DrillholeDatabase, limits: QaqcLimits) -> BatchAssessment:
    """CRM failures, mislabels and contaminated blanks of the whole database."""
    evaluations, mislabels = evaluate_crms(db.qc_samples, db.crms, limits)
    failed = sorted({e.batch_id for e in evaluations if e.status in FAILING})
    dl = {"cu_pct": limits.cu_dl, "au_ppm": limits.au_dl}
    contaminated = sorted(
        {
            q.sample_id
            for q in db.qc_samples
            if q.qc_type is QcType.BLANK
            and any(
                (v := _value(q, e)) is not None
                and blank_exceeds(float(v), dl[e], limits.blank_multiplier)
                for e in ELEMENTS
            )
        }
    )
    return BatchAssessment(tuple(evaluations), tuple(failed), tuple(mislabels), tuple(contaminated))


def reassay_requests(
    db: DrillholeDatabase, assessment: BatchAssessment, limits: QaqcLimits
) -> tuple[ReassayRequest, ...]:
    """Re-assay list: every routine sample of a failed batch and the neighbours of a bad blank.

    A sample on both lists appears once, under ``failed_batch``.
    """
    routine = [a for a in db.assays if a.sample_status == "ASSAYED"]
    requests: dict[str, ReassayRequest] = {}
    failed = set(assessment.failed_batches)
    for a in routine:
        if a.batch_id in failed:
            requests[a.sample_id] = ReassayRequest(
                a.sample_id,
                a.hole_id,
                a.from_m,
                a.to_m,
                a.batch_id,
                "failed_batch",
                f"batch {a.batch_id} failed its CRM control",
            )
    blanks = {q.sample_id: q for q in db.qc_samples if q.qc_type is QcType.BLANK}
    for blank_id in assessment.contaminated_blanks:
        blank = blanks[blank_id]
        for a in _adjacent(routine, blank, limits.adjacent_samples):
            requests.setdefault(
                a.sample_id,
                ReassayRequest(
                    a.sample_id,
                    a.hole_id,
                    a.from_m,
                    a.to_m,
                    a.batch_id,
                    "blank_adjacent",
                    f"processed next to contaminated blank {blank_id}",
                ),
            )
    return tuple(sorted(requests.values(), key=lambda r: (r.batch_id, r.sample_id)))


def _adjacent(routine: list[Assay], blank: QcSample, n: int) -> list[Assay]:
    """The sample the blank follows, and the next ``n`` routine samples of the same batch."""
    batch = sorted((a for a in routine if a.batch_id == blank.batch_id), key=lambda a: a.sample_id)
    ids = [a.sample_id for a in batch]
    if blank.preceding_sample_id not in ids:
        return []
    k = ids.index(blank.preceding_sample_id)
    return batch[k : k + 1 + n]


def impact_analysis(db: DrillholeDatabase, assessment: BatchAssessment) -> tuple[BatchImpact, ...]:
    """Per failed batch: metres, mean grades, the CRM bias and the metal the bias explains."""
    total_m = sum(a.to_m - a.from_m for a in db.assays if a.sample_status == "ASSAYED") or 1.0
    out: list[BatchImpact] = []
    for batch in assessment.failed_batches:
        rows = [a for a in db.assays if a.batch_id == batch and a.sample_status == "ASSAYED"]
        length = np.array([a.to_m - a.from_m for a in rows])
        cu = np.array([a.cu_pct if a.cu_pct is not None else 0.0 for a in rows])
        au = np.array([a.au_ppm if a.au_ppm is not None else 0.0 for a in rows])
        bias = {
            e: _mean_bias(
                [
                    x
                    for x in assessment.crm_evaluations
                    if x.batch_id == batch and x.element == e and x.status is not QcStatus.MISLABEL
                ]
            )
            for e in ELEMENTS
        }
        metal = float((length * cu).sum())
        out.append(
            BatchImpact(
                batch_id=batch,
                n_samples=len(rows),
                metres=float(length.sum()),
                holes=tuple(sorted({a.hole_id for a in rows})),
                mean_cu_pct=float((length * cu).sum() / max(length.sum(), 1e-9)),
                mean_au_ppm=float((length * au).sum() / max(length.sum(), 1e-9)),
                cu_bias_pct=100.0 * bias["cu_pct"],
                au_bias_pct=100.0 * bias["au_ppm"],
                cu_metal_pct_m=metal,
                cu_overstated_pct_m=metal * bias["cu_pct"] / (1.0 + bias["cu_pct"]),
                share_of_metres_pct=100.0 * float(length.sum()) / total_m,
            )
        )
    return tuple(out)


def _mean_bias(results: list[CrmEvaluation]) -> float:
    return float(np.mean([r.measured / r.certified - 1.0 for r in results])) if results else 0.0
