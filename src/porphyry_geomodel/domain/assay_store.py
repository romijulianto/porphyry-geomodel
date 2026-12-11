"""The normalised assay store: samples, dispatches, results and the best-value rule (ADR-0033).

A drillhole database does not hold one answer per sample. The same physical sample can be assayed
again after a failed batch, a second laboratory checks some pulps and the first laboratory repeats
some analyses. The store therefore has three tables:

* ``Sample``: one physical sample interval of a hole;
* ``Dispatch``: a sample sent to a laboratory batch (laboratory, method, date); one sample may be
  sent more than once, each time to another batch;
* ``AnalysisResult``: one analysis of one element, with its unit, detection limit, method, batch,
  certificate, result type and dates.

Which result an estimate uses is a decision, so it is one pure function, ``best_values``, and the
PostGIS view ``v_best_value`` states the same rule in SQL (``sql/postgis/views.sql``).

The priority rule, highest first:

1. an accepted re-assay (usable value) is preferred to the original; if there are several, the
   latest reported one;
2. otherwise the original, when its value is usable;
3. otherwise no value: the sample keeps the flag of its original (quarantined, missing, sentinel).

Umpire and duplicate results are checks, never estimation input, and a quarantined, sentinel or
missing result is never chosen. No rule lets an umpire result replace an original: that would be a
decision about which laboratory is right, and it needs its own ADR.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from porphyry_geomodel.domain.drillhole import Interval, ValueFlag

ELEMENTS = ("cu", "au")
ELEMENT_UNITS = {"cu": "pct", "au": "ppm"}

PRIORITY_RULE = (
    "1. An accepted re-assay (usable value) beats the original; of several re-assays the latest "
    "reported one is used.",
    "2. Otherwise the original is used when its value is usable (ok or below_detection).",
    "3. Otherwise there is no value and the sample keeps the flag of its original: a quarantined, "
    "sentinel or missing result is never chosen.",
    "4. An umpire or duplicate result is a check and is never chosen; no rule lets an umpire "
    "result replace an original.",
)


class ResultType(StrEnum):
    """Why an analysis was made."""

    ORIGINAL = "original"  # the routine analysis of the batch the sample was first sent in
    REASSAY = "reassay"  # asked for by QA/QC (failed batch or contaminated blank)
    UMPIRE = "umpire"  # the check at a second laboratory
    DUPLICATE = "duplicate"  # the laboratory's own repeat of the same pulp in the same batch


# A result type that can supply the value of an estimate, in the order of the rule above.
ESTIMATION_TYPES = (ResultType.ORIGINAL, ResultType.REASSAY)
USABLE_FLAGS = (ValueFlag.OK, ValueFlag.BELOW_DETECTION)

RULE_REASSAY = "accepted_reassay"
RULE_ORIGINAL = "original"
RULE_NONE = "no_usable_result"


@dataclass(frozen=True)
class Sample(Interval):
    """One physical sample interval. ``NS`` marks an interval that was not sampled (core loss)."""

    sample_id: str
    sample_status: str = "ASSAYED"


@dataclass(frozen=True)
class Dispatch:
    """A sample sent to a laboratory batch."""

    sample_id: str
    batch_id: str
    laboratory: str
    lab_method: str
    dispatched_on: date | None = None


@dataclass(frozen=True)
class AnalysisResult:
    """One analysis of one element. Cu in percent, Au in g/t (ppm)."""

    result_id: str
    sample_id: str
    element: str  # ``cu`` or ``au``
    value: float | None
    flag: ValueFlag
    unit: str
    detection_limit: float
    method: str
    batch_id: str
    certificate_no: str
    result_type: ResultType
    received_on: date | None = None
    reported_on: date | None = None
    qc_status: str = "accepted"  # ``failed_batch`` or ``blank_adjacent`` (see domain.qaqc_actions)


@dataclass(frozen=True)
class BestValue:
    """The value an estimate uses for one sample and element, and where it came from."""

    sample_id: str
    element: str
    value: float | None
    flag: ValueFlag
    result_id: str
    result_type: ResultType
    rule: str


def result_is_usable(result: AnalysisResult) -> bool:
    """A number with an ``ok`` or ``below_detection`` flag."""
    return result.value is not None and result.flag in USABLE_FLAGS


def _latest_key(result: AnalysisResult) -> tuple[date, str]:
    return (result.reported_on or date.min, result.result_id)


def best_values(results: Iterable[AnalysisResult]) -> tuple[BestValue, ...]:
    """Apply the priority rule: one ``BestValue`` per sample and element that has an original.

    Rows are ordered by sample id and element. A sample with no original and no re-assay (for
    example only an umpire result) has no row.
    """
    groups: dict[tuple[str, str], list[AnalysisResult]] = {}
    for r in results:
        if r.result_type in ESTIMATION_TYPES:
            groups.setdefault((r.sample_id, r.element), []).append(r)
    out: list[BestValue] = []
    for (sample_id, element), rows in sorted(groups.items()):
        reassays = [r for r in rows if r.result_type is ResultType.REASSAY and result_is_usable(r)]
        originals = [r for r in rows if r.result_type is ResultType.ORIGINAL]
        usable_originals = [r for r in originals if result_is_usable(r)]
        if reassays:
            chosen, rule = max(reassays, key=_latest_key), RULE_REASSAY
        elif usable_originals:
            chosen, rule = min(usable_originals, key=lambda r: r.result_id), RULE_ORIGINAL
        else:
            pool = originals or rows
            chosen, rule = min(pool, key=lambda r: r.result_id), RULE_NONE
        usable = result_is_usable(chosen)
        out.append(
            BestValue(
                sample_id,
                element,
                chosen.value if usable else None,
                chosen.flag,
                chosen.result_id,
                chosen.result_type,
                rule,
            )
        )
    return tuple(out)
