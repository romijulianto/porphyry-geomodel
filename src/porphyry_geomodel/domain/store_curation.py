"""Curation of the normalised assay store: treat the extra results, pick the best values (ADR-0031).

The curation of the flat assays (``domain.curation``) treats the original results exactly as
before. This module deals with everything else the store holds:

1. ``treat_extra_results``: re-assay, umpire and duplicate results get the same value treatment as
   an original (a below-detection value is set to half the detection limit, a sentinel becomes
   missing) and the failed-batch policy (a result of a failed batch is quarantined, or kept and
   flagged). A re-assay batch has its own CRM inserts, so it can fail like any other.
2. ``build_store``: the curated samples, dispatches and results, the best value of every sample
   and element by the priority rule (``domain.assay_store``), and the flat assays that compositing
   reads: the treated original unless an accepted re-assay supersedes it.
3. The effect of the re-assays: how many samples change value and by how much.

Nothing is invented: a value is either a delivered result (an original or a re-assay) or absent.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np

from porphyry_geomodel.domain.assay_store import (
    ELEMENTS,
    AnalysisResult,
    BestValue,
    Dispatch,
    ResultType,
    Sample,
    best_values,
    result_is_usable,
)
from porphyry_geomodel.domain.drillhole import Assay, ValueFlag
from porphyry_geomodel.domain.qaqc_actions import FailedBatchPolicy

# (rule, table, hole_id, key, detail): ``domain.curation`` wraps these into its CurationAction
Note = tuple[str, str, str, str, str]
_VALUE_FIELD = {"cu": ("cu_pct", "cu_flag"), "au": ("au_ppm", "au_flag")}


@dataclass(frozen=True)
class ExtraResults:
    """The treated non-original results and the samples whose re-assay is accepted."""

    results: tuple[AnalysisResult, ...]
    notes: tuple[Note, ...]
    covered: frozenset[str]  # samples with an accepted re-assay of every element


@dataclass(frozen=True)
class ReassayChange:
    """What an accepted re-assay does to one value: original as reported against the new value."""

    sample_id: str
    hole_id: str
    from_m: float
    to_m: float
    element: str
    batch_id: str  # the original batch
    reason: str  # ``failed_batch``, ``blank_adjacent`` or ``other``
    original: float | None
    reassay: float
    reassay_batch_id: str

    @property
    def change(self) -> float | None:
        """Re-assay minus original (``None`` when the original has no value)."""
        return None if self.original is None else self.reassay - self.original

    @property
    def change_pct(self) -> float | None:
        """The change as a percentage of the original value."""
        if self.original is None or self.original <= 0.0:
            return None
        return 100.0 * (self.reassay - self.original) / self.original


@dataclass(frozen=True)
class StoreOutcome:
    """The curated store and the flat assays derived from it."""

    assays: tuple[Assay, ...]
    samples: tuple[Sample, ...]
    dispatches: tuple[Dispatch, ...]
    results: tuple[AnalysisResult, ...]
    best: tuple[BestValue, ...]
    changes: tuple[ReassayChange, ...]


def treat_extra_results(
    results: Iterable[AnalysisResult],
    failed_batches: frozenset[str],
    policy: FailedBatchPolicy,
    detection_limits: dict[str, float],
) -> ExtraResults:
    """Value treatment and the failed-batch policy for re-assay, umpire and duplicate results."""
    treated: list[AnalysisResult] = []
    notes: list[Note] = []
    bdl = Counter[str]()
    sentinel = Counter[str]()
    for r in results:
        if r.result_type is ResultType.ORIGINAL:
            continue
        half = detection_limits.get(r.element, r.detection_limit) / 2.0
        if r.flag is ValueFlag.BELOW_DETECTION and r.value != half:
            r = replace(r, value=half)
            bdl[r.batch_id] += 1
        elif r.flag is ValueFlag.SENTINEL:
            r = replace(r, value=None, flag=ValueFlag.MISSING)
            sentinel[r.batch_id] += 1
        if r.batch_id in failed_batches:
            r = replace(r, qc_status="failed_batch")
            if policy is FailedBatchPolicy.QUARANTINE:
                r = replace(r, value=None, flag=ValueFlag.QUARANTINED)
        treated.append(r)
    for batch, n in sorted(bdl.items()):
        notes.append(
            ("bdl_to_half_dl", "result", "", batch, f"{n} below-detection result(s) set to half DL")
        )
    for batch, n in sorted(sentinel.items()):
        notes.append(
            ("sentinel_to_missing", "result", "", batch, f"{n} sentinel result(s) set to missing")
        )
    failed_extra = Counter(
        (r.batch_id, r.result_type.value) for r in treated if r.qc_status == "failed_batch"
    )
    rule = (
        "quarantine_failed_batch" if policy is FailedBatchPolicy.QUARANTINE else "flag_failed_batch"
    )
    for (batch, kind), n in sorted(failed_extra.items()):
        notes.append(
            (
                rule,
                "result",
                "",
                batch,
                f"{kind} batch {batch} failed its CRM control: {n} result(s)",
            )
        )
    covered = _covered_samples(treated)
    return ExtraResults(tuple(treated), tuple(notes), covered)


def _covered_samples(results: Iterable[AnalysisResult]) -> frozenset[str]:
    """Samples whose re-assay is usable for every element of the store."""
    have: dict[str, set[str]] = {}
    for r in results:
        if r.result_type is ResultType.REASSAY and result_is_usable(r):
            have.setdefault(r.sample_id, set()).add(r.element)
    return frozenset(s for s, elements in have.items() if elements >= set(ELEMENTS))


def _template(dispatches: Iterable[Dispatch]) -> dict[str, Dispatch]:
    """One dispatch per batch: laboratory, method and date are those of the whole batch."""
    out: dict[str, Dispatch] = {}
    for d in dispatches:
        out.setdefault(d.batch_id, d)
    return out


def build_store(
    treated: tuple[Assay, ...],
    reported: dict[str, Assay],
    raw_originals: dict[str, AnalysisResult],
    raw_dispatches: tuple[Dispatch, ...],
    extra: ExtraResults,
    reasons: dict[str, str],
) -> StoreOutcome:
    """Build the curated store from the treated originals and the treated extra results.

    ``treated`` are the curated flat assays before any re-assay is applied; ``reported`` maps a
    sample id to the assay as the laboratory reported it (after the value repair, before the
    failed-batch quarantine), for the effect table; ``raw_originals`` maps the original result ids
    to their raw rows (unit, detection limit, method, certificate, dates); ``reasons`` maps a
    sample id to why QA/QC asked for its re-assay.
    """
    samples = tuple(
        Sample(a.hole_id, a.from_m, a.to_m, a.sample_id, a.sample_status) for a in treated
    )
    kept = {a.sample_id for a in treated}
    batch_dispatch = _template(raw_dispatches)

    originals: list[AnalysisResult] = []
    dispatches: list[Dispatch] = []
    for a in treated:
        if a.batch_id:
            base = batch_dispatch.get(a.batch_id)
            dispatches.append(
                Dispatch(
                    a.sample_id,
                    a.batch_id,
                    base.laboratory if base else "",
                    a.lab_method,
                    base.dispatched_on if base else None,
                )
            )
        for element in ELEMENTS:
            rid = a.cu_result_id if element == "cu" else a.au_result_id
            raw = raw_originals.get(rid)
            if raw is None:
                continue
            value_field, flag_field = _VALUE_FIELD[element]
            originals.append(
                replace(
                    raw,
                    sample_id=a.sample_id,
                    value=getattr(a, value_field),
                    flag=getattr(a, flag_field),
                    qc_status=a.qc_status,
                )
            )
    original_keys = {(d.sample_id, d.batch_id) for d in dispatches}
    seen = set(original_keys)
    for d in raw_dispatches:
        key = (d.sample_id, d.batch_id)
        if d.sample_id in kept and key not in seen:  # re-assay and umpire dispatches
            dispatches.append(d)
            seen.add(key)
    extras = tuple(r for r in extra.results if r.sample_id in kept)
    results = (*originals, *extras)
    best = best_values(results)
    by_key = {(b.sample_id, b.element): b for b in best}

    assays: list[Assay] = []
    changes: list[ReassayChange] = []
    for a in treated:
        updates: dict[str, object] = {}
        for element in ELEMENTS:
            b = by_key.get((a.sample_id, element))
            if b is None or b.result_type is not ResultType.REASSAY:
                continue
            value_field, flag_field = _VALUE_FIELD[element]
            updates[value_field] = b.value
            updates[flag_field] = b.flag
            updates[f"{element}_source"] = ResultType.REASSAY.value
            was = reported.get(a.sample_id, a)
            before = getattr(was, value_field)
            before_flag = getattr(was, flag_field)
            changes.append(
                ReassayChange(
                    a.sample_id,
                    a.hole_id,
                    a.from_m,
                    a.to_m,
                    element,
                    a.batch_id,
                    reasons.get(a.sample_id, "other"),
                    before if before_flag in (ValueFlag.OK, ValueFlag.BELOW_DETECTION) else None,
                    float(b.value) if b.value is not None else float("nan"),
                    next((r.batch_id for r in results if r.result_id == b.result_id), ""),
                )
            )
        assays.append(replace(a, **updates) if updates else a)  # type: ignore[arg-type]
    return StoreOutcome(tuple(assays), samples, tuple(dispatches), results, best, tuple(changes))


def summarise_changes(changes: Iterable[ReassayChange]) -> dict[str, float | int]:
    """Counts and sizes of the changes, for the curation report.

    A change is only sized when the original had a value as reported; the others are counted as
    ``restored`` (the re-assay gives a value where the original had none).
    """
    rows = list(changes)
    sized = [c for c in rows if c.change_pct is not None]
    abs_pct = np.array([abs(c.change_pct) for c in sized if c.change_pct is not None])
    out: dict[str, float | int] = {
        "samples": len({c.sample_id for c in rows}),
        "values": len(rows),
        "restored": len(rows) - len(sized),
    }
    for element in ELEMENTS:
        pct = np.array(
            [c.change_pct for c in sized if c.element == element and c.change_pct is not None]
        )
        out[f"{element}_n"] = len(pct)
        out[f"{element}_mean_pct"] = float(pct.mean()) if len(pct) else float("nan")
        out[f"{element}_median_pct"] = float(np.median(pct)) if len(pct) else float("nan")
        out[f"{element}_max_abs_pct"] = float(np.abs(pct).max()) if len(pct) else float("nan")
    out["mean_abs_pct"] = float(abs_pct.mean()) if len(abs_pct) else float("nan")
    cu = [c for c in sized if c.element == "cu"]
    out["cu_metal_original_pct_m"] = float(
        sum((c.to_m - c.from_m) * (c.original or 0.0) for c in cu)
    )
    out["cu_metal_reassay_pct_m"] = float(sum((c.to_m - c.from_m) * c.reassay for c in cu))
    return out
