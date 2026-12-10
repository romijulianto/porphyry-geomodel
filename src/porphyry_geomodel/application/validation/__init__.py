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
from porphyry_geomodel.domain.curation import Terrain


def default_rules(
    terrain: Terrain | None = None, elevation_threshold_m: float = 10.0
) -> list[ValidationRule]:
    """The standard rule set: add a rule class here to extend the validator.

    ``terrain`` is the DTM against which collar elevations are checked (no terrain, no check).
    """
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
    ]
