"""CurateDatabase and the curated repository, with fakes for the ports."""

from dataclasses import dataclass, field, replace

from porphyry_geomodel.application.curate_database import CurateDatabase, CuratedRepository
from porphyry_geomodel.application.results import ValidationReport
from porphyry_geomodel.domain.curation import CurationParams, CurationResult
from porphyry_geomodel.domain.validation import DefectType
from tests.unit.application.fakes import FakeRepository, clean_database


@dataclass
class RecordingCurationStore:
    saved: list[tuple[CurationResult, ValidationReport]] = field(default_factory=list)

    def save(self, result: CurationResult, residual: ValidationReport) -> None:
        self.saved.append((result, residual))


def _defective():  # type: ignore[no-untyped-def]
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], to_m=assays[3].to_m + 1.0)
    assays[6] = replace(assays[6], from_m=assays[6].from_m + 0.6)
    return replace(db, assays=tuple(assays))


def test_execute_saves_and_revalidates_to_zero_errors() -> None:
    store = RecordingCurationStore()
    summary = CurateDatabase(FakeRepository(_defective()), store, CurationParams()).execute()
    assert store.saved == [(summary.result, summary.residual)]
    assert summary.residual_errors == 0
    # Gaps are retained warnings, never silently repaired. Spec 003 (AC50): an overlap is no longer
    # trimmed (that changed a sampled length); the overlapping sample is quarantined instead, which
    # leaves a second gap besides the one created by the shifted interval.
    assert summary.residual.counts_by_type() == {DefectType.INTERVAL_GAP: 2}


def test_curated_repository_serves_the_curated_database() -> None:
    raw = FakeRepository(_defective())
    curated = CuratedRepository(raw, CurationParams()).load()
    holes, rejected = curated.build_drillholes()
    assert rejected == {}
    assert len(holes) == 12
    _, raw_rejected = raw.load().build_drillholes()
    assert len(raw_rejected) == 1
