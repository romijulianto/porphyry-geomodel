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
