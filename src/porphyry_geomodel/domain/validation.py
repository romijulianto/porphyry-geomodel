"""Validation vocabulary shared by the generator manifest, the rules and the reports."""

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    """How serious a finding is for downstream modelling."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class DefectType(StrEnum):
    """Every defect the validator or the QA/QC review can report (and the generator can inject)."""

    OVERLAPPING_INTERVAL = "overlapping_interval"
    INTERVAL_GAP = "interval_gap"
    FROM_GE_TO = "from_ge_to"
    INTERVAL_BEYOND_DEPTH = "interval_beyond_depth"
    MISSING_SURVEY = "missing_survey"
    DUPLICATE_COLLAR = "duplicate_collar"
    DUPLICATE_SAMPLE_ID = "duplicate_sample_id"
    BDL_STRING = "bdl_string"
    SENTINEL_VALUE = "sentinel_value"
    COLLAR_ELEVATION_OUTLIER = "collar_elevation_outlier"
    ORPHAN_RECORD = "orphan_record"
    # Plausibility rules added in spec 004 (AC61).
    DOGLEG_SEVERITY = "dogleg_severity"
    AZIMUTH_JUMP = "azimuth_jump"
    DIP_OUTSIDE_ENVELOPE = "dip_outside_envelope"
    SURVEY_BEYOND_DEPTH = "survey_beyond_depth"
    NEGATIVE_ASSAY_VALUE = "negative_assay_value"
    ASSAY_ABOVE_BOUND = "assay_above_bound"
    ASSAY_UNIT_CONFUSION = "assay_unit_confusion"
    REPORTED_BEFORE_RECEIVED = "reported_before_received"
    RECEIVED_BEFORE_DRILLED = "received_before_drilled"
    SAMPLE_LENGTH_OUTLIER = "sample_length_outlier"
    RECOVERY_OUT_OF_BOUNDS = "recovery_out_of_bounds"
    DENSITY_OUT_OF_BOUNDS = "density_out_of_bounds"
    COLLAR_OUTSIDE_PERMIT = "collar_outside_permit"
    # Integrity of the normalised assay store (spec 005, AC97).
    RESULT_WITHOUT_DISPATCH = "result_without_dispatch"
    DISPATCH_WITHOUT_SAMPLE = "dispatch_without_sample"
    RESULT_UNIT_MISMATCH = "result_unit_mismatch"
    CHECK_WITHOUT_ORIGINAL = "check_without_original"
    # QA/QC findings (reported by the QA/QC review, not by the database validator).
    BIASED_CRM_BATCH = "biased_crm_batch"
    BLANK_CONTAMINATION = "blank_contamination"
    CRM_MISLABEL = "crm_mislabel"


@dataclass(frozen=True)
class ValidationIssue:
    """One finding about one record."""

    defect_type: DefectType
    severity: Severity
    table: str
    hole_id: str
    key: str
    message: str
