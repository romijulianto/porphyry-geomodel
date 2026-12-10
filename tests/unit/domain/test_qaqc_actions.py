"""QA/QC that acts: failed batches, contaminated blanks, CRM mislabels and the re-assay list."""

from dataclasses import replace
from datetime import date

import pytest

from porphyry_geomodel.domain.curation import CurationParams, curate_database
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay, Collar, SurveyStation, ValueFlag
from porphyry_geomodel.domain.qaqc import moving_average
from porphyry_geomodel.domain.qaqc_actions import (
    FailedBatchPolicy,
    QaqcLimits,
    assess_batches,
    impact_analysis,
    reassay_requests,
)
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType

CRMS = (Crm("CRM-L", 0.25, 0.006, 0.25, 0.012), Crm("CRM-H", 1.20, 0.030, 1.60, 0.060))
LIMITS = QaqcLimits()


def _crm(sid: str, batch: str, crm: str, cu: float, au: float) -> QcSample:
    return QcSample(
        sample_id=sid, batch_id=batch, qc_type=QcType.CRM, cu_pct=cu, au_ppm=au, crm_id=crm
    )


def _database(batches: int = 4, per_batch: int = 6, biased: str | None = "B2") -> DrillholeDatabase:
    """One hole of ``batches x per_batch`` 2 m samples; CRM-L inserted twice per batch."""
    assays, qc = [], []
    n = 0
    for b in range(1, batches + 1):
        batch = f"B{b}"
        for _ in range(per_batch):
            assays.append(
                Assay(
                    hole_id="H1",
                    from_m=2.0 * n,
                    to_m=2.0 * n + 2.0,
                    sample_id=f"S{n:03d}",
                    cu_pct=0.5,
                    au_ppm=0.3,
                    batch_id=batch,
                    reported_on=date(2025, 1, b),
                )
            )
            n += 1
        factor = 1.15 if batch == biased else 1.0
        for k in range(2):
            qc.append(_crm(f"Q{b}{k}", batch, "CRM-L", 0.25 * factor, 0.25 * factor))
    collar = Collar("H1", 0.0, 0.0, 1400.0, 2.0 * n)
    surveys = (SurveyStation("H1", 0.0, 0.0, -90.0),)
    return DrillholeDatabase((collar,), surveys, tuple(assays), (), tuple(qc), CRMS)


def test_a_biased_batch_fails_and_its_routine_samples_are_listed_for_re_assay() -> None:
    db = _database()
    assessment = assess_batches(db, LIMITS)
    assert assessment.failed_batches == ("B2",)
    requests = reassay_requests(db, assessment, LIMITS)
    assert {r.sample_id for r in requests} == {f"S{i:03d}" for i in range(6, 12)}
    assert {r.reason for r in requests} == {"failed_batch"}


def test_the_impact_analysis_states_metres_holes_and_the_overstated_metal() -> None:
    db = _database()
    (impact,) = impact_analysis(db, assess_batches(db, LIMITS))
    assert impact.batch_id == "B2"
    assert impact.holes == ("H1",)
    assert impact.metres == pytest.approx(12.0)
    assert impact.cu_bias_pct == pytest.approx(15.0)
    assert impact.cu_overstated_pct_m == pytest.approx(impact.cu_metal_pct_m * 0.15 / 1.15)
    assert impact.share_of_metres_pct == pytest.approx(25.0)


def test_a_contaminated_blank_sends_the_adjacent_samples_to_re_assay() -> None:
    db = _database(biased=None)
    blank = QcSample(
        sample_id="BL1", batch_id="B3", qc_type=QcType.BLANK, cu_pct=0.05, au_ppm=0.2,
        preceding_sample_id="S012",
    )  # fmt: skip
    db = replace(db, qc_samples=(*db.qc_samples, blank))
    assessment = assess_batches(db, LIMITS)
    assert assessment.contaminated_blanks == ("BL1",)
    requests = reassay_requests(db, assessment, LIMITS)
    assert [r.sample_id for r in requests] == ["S012", "S013", "S014"]  # the one before + next two
    assert {r.reason for r in requests} == {"blank_adjacent"}


def test_a_mislabelled_crm_is_detected_and_kept_out_of_the_control_series() -> None:
    db = _database(biased=None)
    swapped = _crm("QX", "B1", "CRM-L", 1.19, 1.62)  # a CRM-H result labelled CRM-L
    db = replace(db, qc_samples=(*db.qc_samples, swapped))
    assessment = assess_batches(db, LIMITS)
    assert [(m.sample_id, m.labelled_as, m.matches) for m in assessment.mislabels] == [
        ("QX", "CRM-L", "CRM-H")
    ]
    assert assessment.failed_batches == ()  # the mislabel does not fail batch B1


def test_quarantine_holds_failed_batch_values_out_and_never_edits_a_length() -> None:
    db = _database()
    result = curate_database(db, CurationParams())
    by_id = {a.sample_id: a for a in result.database.assays}
    assert all(by_id[f"S{i:03d}"].cu_flag is ValueFlag.QUARANTINED for i in range(6, 12))
    assert all(by_id[f"S{i:03d}"].cu_flag is ValueFlag.OK for i in (0, 5, 12))
    assert all(a.to_m - a.from_m == 2.0 for a in result.database.assays)
    queries = [q for q in result.queries if q.rule == "quarantine_failed_batch"]
    assert queries
    assert {q.owner for q in queries} == {"laboratory"}


def test_include_flagged_keeps_the_values_but_marks_the_batch() -> None:
    params = CurationParams(failed_batch_policy=FailedBatchPolicy.INCLUDE_FLAGGED)
    result = curate_database(_database(), params)
    flagged = [a for a in result.database.assays if a.qc_status == "failed_batch"]
    assert len(flagged) == 6
    assert all(a.cu_flag is ValueFlag.OK and a.cu_pct == 0.5 for a in flagged)


def test_the_extract_is_dated_and_versioned() -> None:
    result = curate_database(_database(), CurationParams(extract_version=3))
    assert result.extract.label == "BH-extract-2025-01-04-v3"  # the latest laboratory report


def test_holes_without_a_survey_use_the_plan_with_a_low_confidence_flag() -> None:
    db = _database(biased=None)
    collar = replace(db.collars[0], plan_azimuth=120.0, plan_dip=-60.0)
    db = replace(db, collars=(collar,), surveys=())
    result = curate_database(db, CurationParams())
    assert result.excluded == ()
    assert result.low_confidence_holes == frozenset({"H1"})
    assert result.database.surveys[0].source == "planned"
    assert result.database.collars[0].survey_confidence == "LOW"
    assert any(q.rule == "planned_orientation_low_confidence" for q in result.queries)
    unplanned = replace(db, collars=(replace(collar, plan_azimuth=None, plan_dip=None),))
    assert [e.hole_id for e in curate_database(unplanned, CurationParams()).excluded] == ["H1"]


def test_moving_average_of_a_crm_series() -> None:
    assert moving_average([1.0, 2.0, 3.0, 4.0], 2) == [1.0, 1.5, 2.5, 3.5]
    with pytest.raises(ValueError, match="window"):
        moving_average([1.0], 0)
