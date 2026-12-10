"""Validation rules, one strategy class per defect type."""

from porphyry_geomodel.application.ports import ValidationRule
from porphyry_geomodel.application.validation.assay_rules import (
    BelowDetectionStringRule,
    DuplicateSampleIdRule,
    SentinelValueRule,
)
from porphyry_geomodel.application.validation.collar_rules import (
    CollarElevationOutlierRule,
    DuplicateCollarRule,
    MissingSurveyRule,
    OrphanRecordRule,
)
from porphyry_geomodel.application.validation.interval_rules import (
    FromNotBelowToRule,
    IntervalBeyondDepthRule,
    IntervalGapRule,
    OverlappingIntervalsRule,
)


def default_rules() -> list[ValidationRule]:
    """The standard rule set: add a rule class here to extend the validator."""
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
        CollarElevationOutlierRule(),
        OrphanRecordRule(),
    ]
