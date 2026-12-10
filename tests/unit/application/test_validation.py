"""Validation rules (one per defect type) and the ValidateDatabase use case (AC3)."""

from dataclasses import replace

import numpy as np
import pytest

from porphyry_geomodel.application.validate_database import ValidateDatabase
from porphyry_geomodel.application.validation import default_rules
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
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import SurveyStation, ValueFlag
from porphyry_geomodel.domain.qc_records import QcSample, QcType
from porphyry_geomodel.domain.validation import DefectType, Severity
from tests.unit.application.fakes import (
    FakeRepository,
    RecordingWriter,
    clean_database,
    with_assay,
)


def test_clean_database_has_no_issues_under_the_default_rules() -> None:
    writer = RecordingWriter()
    report = ValidateDatabase(FakeRepository(clean_database()), writer).execute()
    assert report.is_clean
    assert report.error_count == 0
    assert writer.reports == [report]
    assert report.tables_checked["collar"] == 12


def test_overlap_is_reported_once() -> None:
    db = with_assay(clean_database(), 3, to_m=clean_database().assays[3].to_m + 1.0)
    issues = OverlappingIntervalsRule().check(db)
    assert len(issues) == 1
    assert issues[0].defect_type is DefectType.OVERLAPPING_INTERVAL
    assert not IntervalGapRule().check(db)


def test_gap_is_reported_once_and_start_of_hole_is_not_a_gap() -> None:
    db = clean_database()
    db = with_assay(db, 0, from_m=1.0)  # first sample starts below the collar: not a gap
    assert not IntervalGapRule().check(db)
    db = with_assay(db, 4, from_m=db.assays[4].from_m + 0.6)
    assert len(IntervalGapRule().check(db)) == 1


def test_reversed_interval_counts_once_and_does_not_cascade() -> None:
    base = clean_database()
    a = base.assays[3]
    db = with_assay(base, 3, from_m=a.to_m, to_m=a.from_m)
    assert len(FromNotBelowToRule().check(db)) == 1
    assert not OverlappingIntervalsRule().check(db)
    assert not IntervalGapRule().check(db)


def test_interval_beyond_hole_depth() -> None:
    base = clean_database()
    db = with_assay(base, 9, to_m=base.assays[9].to_m + 2.0)
    (issue,) = IntervalBeyondDepthRule().check(db)
    assert issue.hole_id == "H00"


def test_missing_survey_and_orphans() -> None:
    base = clean_database()
    db = replace(base, surveys=tuple(s for s in base.surveys if s.hole_id != "H03"))
    (issue,) = MissingSurveyRule().check(db)
    assert issue.hole_id == "H03"
    db = replace(base, surveys=(*base.surveys, SurveyStation("GHOST", 0.0, 0.0, -60.0)))
    (orphan,) = OrphanRecordRule().check(db)
    assert orphan.hole_id == "GHOST"


def test_duplicate_collar_counts_extra_records() -> None:
    base = clean_database()
    db = replace(base, collars=(*base.collars, replace(base.collars[2], x=base.collars[2].x + 1)))
    (issue,) = DuplicateCollarRule().check(db)
    assert issue.hole_id == base.collars[2].hole_id


def test_duplicate_sample_id_includes_qc_namespace() -> None:
    base = clean_database()
    db = with_assay(base, 5, sample_id=base.assays[1].sample_id)
    assert len(DuplicateSampleIdRule().check(db)) == 1
    clash = QcSample(
        sample_id=base.assays[0].sample_id,
        batch_id="B1",
        qc_type=QcType.BLANK,
        cu_pct=0.001,
        au_ppm=0.005,
    )
    assert (
        len(DuplicateSampleIdRule().check(replace(base, qc_samples=(*base.qc_samples, clash)))) == 1
    )


def test_bdl_strings_and_sentinels_are_counted_per_cell() -> None:
    db = with_assay(clean_database(), 1, au_ppm=0.005, au_flag=ValueFlag.BELOW_DETECTION)
    db = with_assay(db, 2, cu_pct=None, cu_flag=ValueFlag.SENTINEL)
    db = with_assay(db, 2, au_ppm=None, au_flag=ValueFlag.SENTINEL)
    assert len(BelowDetectionStringRule().check(db)) == 1
    assert len(SentinelValueRule().check(db)) == 2
    assert BelowDetectionStringRule().severity is Severity.WARNING
    assert SentinelValueRule().severity is Severity.ERROR


def _dtm(x, y):  # type: ignore[no-untyped-def]
    return 1400.0 + 0.2 * np.asarray(x, dtype=float)


def test_elevation_outlier_is_flagged_against_the_dtm_and_needs_one() -> None:
    """Spec 003 (AC50): the reference is the DTM, so a small database is checked as well."""
    base = clean_database()
    collars = [replace(c, z=float(_dtm(c.x, c.y))) for c in base.collars]
    collars[5] = replace(collars[5], z=collars[5].z + 90.0)
    db = replace(base, collars=tuple(collars))
    (issue,) = CollarElevationOutlierRule(_dtm, 10.0).check(db)
    assert issue.hole_id == collars[5].hole_id
    assert CollarElevationOutlierRule(_dtm, 100.0).check(db) == []  # inside the threshold
    assert CollarElevationOutlierRule().check(db) == []  # no DTM: nothing to check against
    tiny = replace(base, collars=tuple(collars[:3]))
    assert CollarElevationOutlierRule(_dtm, 10.0).check(tiny) == []


def test_every_default_rule_covers_a_distinct_defect_type() -> None:
    types = [r.defect_type for r in default_rules()]
    assert len(types) == len(set(types))


def test_validator_accepts_a_custom_rule_set() -> None:
    class AlwaysOne:
        defect_type = DefectType.ORPHAN_RECORD
        severity = Severity.INFO

        def check(self, database: DrillholeDatabase):
            return OrphanRecordRule().check(
                replace(database, surveys=(SurveyStation("X", 0, 0, -60),))
            )

    report = ValidateDatabase(
        FakeRepository(clean_database()), RecordingWriter(), [AlwaysOne()]
    ).execute()
    assert report.counts_by_type() == {DefectType.ORPHAN_RECORD: 1}


@pytest.mark.parametrize("n", [0, 1])
def test_empty_or_single_hole_database_does_not_crash(n: int) -> None:
    report = ValidateDatabase(FakeRepository(clean_database(n)), RecordingWriter()).execute()
    assert report.is_clean
