"""QA/QC reference records: certified reference materials and QC sample results."""

from dataclasses import dataclass
from enum import StrEnum


class QcType(StrEnum):
    """Kind of QC insert."""

    CRM = "crm"
    BLANK = "blank"
    DUPLICATE = "duplicate"


@dataclass(frozen=True)
class Crm:
    """Certified reference material: certified value and standard deviation per element."""

    crm_id: str
    cu_cert: float
    cu_sd: float
    au_cert: float
    au_sd: float


@dataclass(frozen=True, kw_only=True)
class QcSample:
    """A QC insert with its laboratory result.

    ``crm_id`` is set for CRMs, ``parent_sample_id`` for duplicates and
    ``preceding_sample_id`` is the sample processed just before (relevant for blanks).
    """

    sample_id: str
    batch_id: str
    qc_type: QcType
    cu_pct: float | None
    au_ppm: float | None
    crm_id: str | None = None
    parent_sample_id: str | None = None
    preceding_sample_id: str | None = None
    duplicate_type: str | None = None  # ``field``, ``coarse`` or ``pulp`` for duplicates
