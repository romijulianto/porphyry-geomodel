"""Use case: review CRM, blank and duplicate QA/QC results and say what must be done about them."""

import numpy as np

from porphyry_geomodel.application.ports import (
    DrillholeRepository,
    QaqcActionWriter,
    QaqcRenderer,
)
from porphyry_geomodel.application.results import (
    BlankResult,
    CrmResult,
    DuplicatePair,
    DuplicateTypeSummary,
    MovingBias,
    QaqcReview,
    UmpireReview,
)
from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.domain.assay_store import AnalysisResult, ResultType
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.domain.qaqc import (
    QcStatus,
    blank_exceeds,
    blank_threshold,
    hard,
    hard_percentile,
    moving_average,
)
from porphyry_geomodel.domain.qaqc_actions import (
    BatchAssessment,
    assess_batches,
    impact_analysis,
    reassay_requests,
)
from porphyry_geomodel.domain.qc_records import QcType
from porphyry_geomodel.domain.umpire import umpire_statistics

ELEMENTS = ("cu_pct", "au_ppm")
DUPLICATE_TYPES = ("field", "coarse", "pulp")


class ReviewQaqc:
    """Evaluates every QC insert against control limits, derives the actions and renders them."""

    def __init__(
        self,
        repository: DrillholeRepository,
        renderer: QaqcRenderer,
        thresholds: QaqcThresholds | None = None,
        actions: QaqcActionWriter | None = None,
    ) -> None:
        """Wire the repository, the chart renderer, the control limits and the action writer."""
        self._repository = repository
        self._renderer = renderer
        self._t = thresholds or QaqcThresholds()
        self._actions = actions

    def execute(self) -> QaqcReview:
        """Run the review, render the charts, write the actions and return the findings."""
        db = self._repository.load()
        limits = self._t.limits()
        assessment = assess_batches(db, limits)
        crm_results = self._crm(assessment)
        blanks = self._blanks(db)
        duplicates = self._duplicates(db)
        review = QaqcReview(
            crm_results=tuple(crm_results),
            blank_results=tuple(blanks),
            duplicate_pairs=tuple(duplicates),
            flagged_batches=assessment.failed_batches,
            contaminated_blanks=assessment.contaminated_blanks,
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
            mislabels=assessment.mislabels,
            reassay_requests=reassay_requests(db, assessment, limits),
            impact=impact_analysis(db, assessment),
            duplicate_summary=tuple(_duplicate_summary(duplicates)),
            moving_bias=tuple(_moving_bias(crm_results, self._t.moving_window)),
            umpire=self._umpire(db, assessment),
        )
        self._renderer.render(review)
        if self._actions is not None:
            self._actions.write(review)
        return review

    @staticmethod
    def _crm(assessment: BatchAssessment) -> list[CrmResult]:
        return [
            CrmResult(
                e.sample_id,
                e.batch_id,
                e.crm_id,
                e.element,
                e.measured,
                e.certified,
                e.z,
                e.status,
                e.run_index,
                e.matches_crm,
            )
            for e in assessment.crm_evaluations
        ]

    def _umpire(self, db: DrillholeDatabase, assessment: BatchAssessment) -> UmpireReview | None:
        """Pair each umpire result with the original of the same sample and element.

        Originals of a failed batch are left out (their bias is known and handled by the
        re-assay), as are pairs where either result is not an accepted number.
        """
        umpire_rows = [r for r in db.results if r.result_type is ResultType.UMPIRE]
        if not umpire_rows:
            return None
        failed = set(assessment.failed_batches)
        originals: dict[tuple[str, str], AnalysisResult] = {}
        for r in db.results:
            if r.result_type is ResultType.ORIGINAL:
                originals.setdefault((r.sample_id, r.element), r)
        labs = {d.batch_id: d.laboratory for d in db.dispatches}
        dl = self._t.detection_limits
        limits = {"cu": dl.cu_pct, "au": dl.au_ppm}
        pairs: dict[str, list[tuple[float, float]]] = {"cu_pct": [], "au_ppm": []}
        names = {"cu": "cu_pct", "au": "au_ppm"}
        excluded_samples: set[str] = set()
        for u in umpire_rows:
            o = originals.get((u.sample_id, u.element))
            if o is None or u.element not in names:
                continue
            if o.batch_id in failed:
                excluded_samples.add(u.sample_id)
                continue
            if _accepted(o) and _accepted(u):
                pairs[names[u.element]].append((float(o.value or 0.0), float(u.value or 0.0)))
        statistics = tuple(
            umpire_statistics(pairs[names[e]], names[e], self._t.umpire, limits[e])
            for e in ("cu", "au")
        )
        laboratories = sorted({labs.get(u.batch_id, "") for u in umpire_rows} - {""})
        return UmpireReview(
            statistics=statistics,
            pairs={k: tuple(v) for k, v in pairs.items()},
            n_samples=len({u.sample_id for u in umpire_rows}),
            n_failed_batch_excluded=len(excluded_samples),
            laboratory=", ".join(laboratories),
        )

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
            kind = q.duplicate_type or "field"
            limit = self._t.duplicate_limit(kind)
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
                        h <= limit,
                        kind,
                        limit,
                    )
                )
        return out


def _accepted(result: AnalysisResult) -> bool:
    return result.value is not None and result.flag is ValueFlag.OK


def _fraction(flags: list[bool]) -> float:
    return float("nan") if not flags else sum(flags) / len(flags)


def _duplicate_summary(pairs: list[DuplicatePair]) -> list[DuplicateTypeSummary]:
    out: list[DuplicateTypeSummary] = []
    for kind in DUPLICATE_TYPES:
        for element in ELEMENTS:
            own = [p for p in pairs if p.duplicate_type == kind and p.element == element]
            if not own:
                continue
            out.append(
                DuplicateTypeSummary(
                    kind,
                    element,
                    len(own),
                    hard_percentile([(p.original, p.duplicate) for p in own]),
                    own[0].limit,
                    _fraction([p.passes for p in own]),
                )
            )
    return out


def _batch_mean_z(results: list[CrmResult]) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = {}
    for r in results:
        if r.status is QcStatus.MISLABEL:
            continue
        grouped.setdefault(r.element, {}).setdefault(r.batch_id, []).append(r.z)
    return {e: {b: float(np.mean(v)) for b, v in sorted(g.items())} for e, g in grouped.items()}


def _moving_bias(results: list[CrmResult], window: int) -> list[MovingBias]:
    """Trailing moving average of the relative bias of each CRM, in run order (mislabels out)."""
    out: list[MovingBias] = []
    for element in ELEMENTS:
        for crm_id in sorted({r.crm_id for r in results}):
            rows = sorted(
                (
                    r
                    for r in results
                    if r.crm_id == crm_id
                    and r.element == element
                    and r.status is not QcStatus.MISLABEL
                ),
                key=lambda r: r.run_index,
            )
            if not rows:
                continue
            bias = [100.0 * (r.measured / r.certified - 1.0) for r in rows]
            out.append(
                MovingBias(
                    crm_id,
                    element,
                    window,
                    tuple(r.run_index for r in rows),
                    tuple(r.batch_id for r in rows),
                    tuple(moving_average(bias, window)),
                )
            )
    return out
