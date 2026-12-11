"""Validation rules, one strategy class per defect type."""

from porphyry_geomodel.application.ports import ValidationRule
from porphyry_geomodel.application.validation.assay_rules import (
    AssayAboveBoundRule,
    AssayUnitConfusionRule,
    BelowDetectionStringRule,
    DuplicateSampleIdRule,
    NegativeAssayValueRule,
    SentinelValueRule,
)
from porphyry_geomodel.application.validation.collar_rules import (
    CollarElevationOutlierRule,
    CollarOutsidePermitRule,
    Containment,
    DuplicateCollarRule,
    MissingSurveyRule,
    OrphanRecordRule,
)
from porphyry_geomodel.application.validation.core_rules import (
    DensityBoundsRule,
    RecoveryBoundsRule,
)
from porphyry_geomodel.application.validation.date_rules import (
    ReceivedBeforeDrilledRule,
    ReportedBeforeReceivedRule,
)
from porphyry_geomodel.application.validation.interval_rules import (
    FromNotBelowToRule,
    IntervalBeyondDepthRule,
    IntervalGapRule,
    OverlappingIntervalsRule,
    SampleLengthOutlierRule,
)
from porphyry_geomodel.application.validation.store_rules import (
    CheckWithoutOriginalRule,
    DispatchWithoutSampleRule,
    ResultUnitMismatchRule,
    ResultWithoutDispatchRule,
)
from porphyry_geomodel.application.validation.survey_rules import (
    AzimuthJumpRule,
    DipEnvelopeRule,
    DoglegSeverityRule,
    SurveyBeyondDepthRule,
)
from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.curation import Terrain


def default_rules(
    terrain: Terrain | None = None,
    elevation_threshold_m: float = 10.0,
    thresholds: ValidationThresholds | None = None,
    permit: Containment | None = None,
) -> list[ValidationRule]:
    """The standard rule set: add a rule class here to extend the validator.

    ``terrain`` is the DTM against which collar elevations are checked (no terrain, no check);
    ``permit`` tells whether a mine-grid position is inside the permit (none, no check);
    ``thresholds`` are the alert levels of the plausibility rules (spec 004, AC61).
    """
    t = thresholds or ValidationThresholds()
    return [
        FromNotBelowToRule(),
        OverlappingIntervalsRule(),
        IntervalGapRule(),
        IntervalBeyondDepthRule(),
        MissingSurveyRule(),
        DuplicateCollarRule(),
        DuplicateSampleIdRule(),
        BelowDetectionStringRule(),
        SentinelValueRule(),
        CollarElevationOutlierRule(terrain, elevation_threshold_m),
        OrphanRecordRule(),
        DoglegSeverityRule(t),
        AzimuthJumpRule(t),
        DipEnvelopeRule(t),
        SurveyBeyondDepthRule(),
        NegativeAssayValueRule(),
        AssayAboveBoundRule(t),
        AssayUnitConfusionRule(t),
        ReportedBeforeReceivedRule(),
        ReceivedBeforeDrilledRule(),
        SampleLengthOutlierRule(t),
        RecoveryBoundsRule(),
        DensityBoundsRule(t),
        CollarOutsidePermitRule(permit),
        ResultWithoutDispatchRule(),
        DispatchWithoutSampleRule(),
        ResultUnitMismatchRule(),
        CheckWithoutOriginalRule(),
    ]
