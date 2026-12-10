"""Use case: review CRM, blank and duplicate QA/QC results."""

import numpy as np

from porphyry_geomodel.application.ports import DrillholeRepository, QaqcRenderer
from porphyry_geomodel.application.results import (
    BlankResult,
    CrmResult,
    DuplicatePair,
    QaqcReview,
)
from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.qaqc import (
    QcStatus,
    blank_exceeds,
    blank_threshold,
    flag_series,
    hard,
    hard_percentile,
    z_score,
)
from porphyry_geomodel.domain.qc_records import QcType

ELEMENTS = ("cu_pct", "au_ppm")
_FLAGGED = (QcStatus.FAILURE, QcStatus.CONSECUTIVE_WARNING)


class ReviewQaqc:
    """Evaluates every QC insert against control limits and hands the review to the renderer."""

    def __init__(
        self,
        repository: DrillholeRepository,
        renderer: QaqcRenderer,
        thresholds: QaqcThresholds | None = None,
    ) -> None:
        """Wire the repository, the chart renderer and the control limits."""
        self._repository = repository
        self._renderer = renderer
        self._t = thresholds or QaqcThresholds()

    def execute(self) -> QaqcReview:
        """Run the review, render the charts and return the findings."""
        db = self._repository.load()
        crm_results = self._crm(db)
        blanks = self._blanks(db)
        duplicates = self._duplicates(db)
        flagged = sorted({r.batch_id for r in crm_results if r.status in _FLAGGED})
        contaminated = sorted({b.sample_id for b in blanks if b.exceeds})
        review = QaqcReview(
            crm_results=tuple(crm_results),
            blank_results=tuple(blanks),
            duplicate_pairs=tuple(duplicates),
            flagged_batches=tuple(flagged),
            contaminated_blanks=tuple(contaminated),
            hard_p90={
                e: hard_percentile(
                    [(p.original, p.duplicate) for p in duplicates if p.element == e]
                )
                for e in ELEMENTS
            },
            duplicate_pass_fraction={
                e: _fraction([p.passes for p in duplicates if p.element == e]) for e in ELEMENTS
            },
            batch_mean_z=_batch_mean_z(crm_results),
        )
        self._renderer.render(review)
        return review

    def _crm(self, db: DrillholeDatabase) -> list[CrmResult]:
        crms = {c.crm_id: c for c in db.crms}
        certified = {
            "cu_pct": {k: (c.cu_cert, c.cu_sd) for k, c in crms.items()},
            "au_ppm": {k: (c.au_cert, c.au_sd) for k, c in crms.items()},
        }
        samples = sorted(
            (q for q in db.qc_samples if q.qc_type is QcType.CRM and q.crm_id in crms),
            key=lambda q: (q.batch_id, q.sample_id),
        )
        out: list[CrmResult] = []
        for element in ELEMENTS:
            for crm_id in sorted({q.crm_id for q in samples if q.crm_id}):
                series = [q for q in samples if q.crm_id == crm_id]
                series = [q for q in series if getattr(q, element) is not None]
                cert, sd = certified[element][crm_id]
                zs = [z_score(float(getattr(q, element)), cert, sd) for q in series]
                flags = flag_series(zs, self._t.warn_sd, self._t.fail_sd)
                out.extend(
                    CrmResult(
                        q.sample_id,
                        q.batch_id,
                        crm_id,
                        element,
                        float(getattr(q, element)),
                        cert,
                        z,
                        status,
                        i,
                    )
                    for i, (q, z, status) in enumerate(zip(series, zs, flags, strict=True))
                )
        return out

    def _blanks(self, db: DrillholeDatabase) -> list[BlankResult]:
        dl = self._t.detection_limits
        limits = {"cu_pct": dl.cu_pct, "au_ppm": dl.au_ppm}
        by_id = {a.sample_id: a for a in db.assays}
        out: list[BlankResult] = []
        for q in db.qc_samples:
            if q.qc_type is not QcType.BLANK:
                continue
            prev = by_id.get(q.preceding_sample_id or "")
            for element in ELEMENTS:
                value = getattr(q, element)
                if value is None:
                    continue
                out.append(
                    BlankResult(
                        q.sample_id,
                        q.batch_id,
                        element,
                        float(value),
                        blank_threshold(limits[element], self._t.blank_multiplier),
                        blank_exceeds(float(value), limits[element], self._t.blank_multiplier),
                        q.preceding_sample_id or "",
                        None if prev is None else getattr(prev, element),
                    )
                )
        return out

    def _duplicates(self, db: DrillholeDatabase) -> list[DuplicatePair]:
        dl = self._t.detection_limits
        limits = {"cu_pct": dl.cu_pct, "au_ppm": dl.au_ppm}
        parents = {a.sample_id: a for a in db.assays}
        out: list[DuplicatePair] = []
        for q in db.qc_samples:
            parent = parents.get(q.parent_sample_id or "")
            if q.qc_type is not QcType.DUPLICATE or parent is None:
                continue
            for element in ELEMENTS:
                original, duplicate = getattr(parent, element), getattr(q, element)
                if original is None or duplicate is None or original < 0 or duplicate < 0:
                    continue
                if (
                    0.5 * (original + duplicate)
                    < self._t.duplicate_min_dl_multiplier * limits[element]
                ):
                    continue
                h = hard(original, duplicate)
                out.append(
                    DuplicatePair(
                        q.sample_id,
                        parent.sample_id,
                        q.batch_id,
                        element,
                        original,
                        duplicate,
                        h,
                        h <= self._t.duplicate_hard_max,
                    )
                )
        return out


def _fraction(flags: list[bool]) -> float:
    return float("nan") if not flags else sum(flags) / len(flags)


def _batch_mean_z(results: list[CrmResult]) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = {}
    for r in results:
        grouped.setdefault(r.element, {}).setdefault(r.batch_id, []).append(r.z)
    return {e: {b: float(np.mean(v)) for b, v in sorted(g.items())} for e, g in grouped.items()}
