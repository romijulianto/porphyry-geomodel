"""Result objects returned by the use cases."""

from dataclasses import dataclass, field

from porphyry_geomodel.domain.capping import CapThresholds
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.qaqc import QcStatus
from porphyry_geomodel.domain.qaqc_actions import BatchImpact, Mislabel, ReassayRequest
from porphyry_geomodel.domain.umpire import UmpireStatistics
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


@dataclass(frozen=True)
class ValidationReport:
    """All issues found by the validator."""

    issues: tuple[ValidationIssue, ...]
    tables_checked: dict[str, int] = field(default_factory=dict)

    def counts_by_type(self) -> dict[DefectType, int]:
        """Number of issues per defect type."""
        counts: dict[DefectType, int] = {}
        for issue in self.issues:
            counts[issue.defect_type] = counts.get(issue.defect_type, 0) + 1
        return counts

    @property
    def error_count(self) -> int:
        """Issues of severity ``error``."""
        return sum(1 for i in self.issues if i.severity is Severity.ERROR)

    @property
    def is_clean(self) -> bool:
        """True when no issue of any severity was found."""
        return not self.issues


@dataclass(frozen=True)
class CrmResult:
    """A CRM result against its certified value for one element."""

    sample_id: str
    batch_id: str
    crm_id: str
    element: str
    measured: float
    certified: float
    z: float
    status: QcStatus
    run_index: int
    matches_crm: str | None = None  # a mislabel: the CRM the value really matches


@dataclass(frozen=True)
class BlankResult:
    """A blank result against its action limit."""

    sample_id: str
    batch_id: str
    element: str
    measured: float
    limit: float
    exceeds: bool
    preceding_sample_id: str
    preceding_grade: float | None


@dataclass(frozen=True)
class DuplicatePair:
    """A field duplicate and its parent for one element."""

    sample_id: str
    parent_id: str
    batch_id: str
    element: str
    original: float
    duplicate: float
    hard: float
    passes: bool
    duplicate_type: str = "field"
    limit: float = 0.10


@dataclass(frozen=True)
class DuplicateTypeSummary:
    """Duplicate precision of one duplicate type and element against its own HARD limit."""

    duplicate_type: str
    element: str
    n_pairs: int
    hard_p90: float
    limit: float
    pass_fraction: float


@dataclass(frozen=True)
class MovingBias:
    """Moving-average bias (% of the certified value) of one CRM and element, in run order."""

    crm_id: str
    element: str
    window: int
    run_index: tuple[int, ...]
    batch_ids: tuple[str, ...]
    bias_pct: tuple[float, ...]


@dataclass(frozen=True)
class UmpireReview:
    """The umpire check: paired statistics per element and the pairs behind them.

    ``pairs`` maps ``cu_pct`` or ``au_ppm`` to the ``(original, umpire)`` values used (accepted
    originals only); ``n_failed_batch_excluded`` counts the samples left out because their
    original belongs to a failed batch.
    """

    statistics: tuple[UmpireStatistics, ...]
    pairs: dict[str, tuple[tuple[float, float], ...]]
    n_samples: int
    n_failed_batch_excluded: int
    laboratory: str


@dataclass(frozen=True)
class QaqcReview:
    """Everything the QA/QC review found."""

    crm_results: tuple[CrmResult, ...]
    blank_results: tuple[BlankResult, ...]
    duplicate_pairs: tuple[DuplicatePair, ...]
    flagged_batches: tuple[str, ...]
    contaminated_blanks: tuple[str, ...]
    hard_p90: dict[str, float]
    duplicate_pass_fraction: dict[str, float]
    batch_mean_z: dict[str, dict[str, float]]
    mislabels: tuple[Mislabel, ...] = ()
    reassay_requests: tuple[ReassayRequest, ...] = ()
    impact: tuple[BatchImpact, ...] = ()
    duplicate_summary: tuple[DuplicateTypeSummary, ...] = ()
    moving_bias: tuple[MovingBias, ...] = ()
    umpire: UmpireReview | None = None


@dataclass(frozen=True)
class DesurveyResult:
    """Traces of the holes that could be desurveyed and the reason for those that could not."""

    traces: dict[str, DesurveyedTrace]
    rejected: dict[str, str]


@dataclass(frozen=True)
class CompositeResult:
    """Composites with positions and capping thresholds."""

    composites: tuple[Composite, ...]
    thresholds: dict[str, CapThresholds]
    rejected: dict[str, str]
    composite_length_m: float
