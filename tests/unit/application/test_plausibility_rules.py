"""Plausibility rules of spec 004 (AC61): each has a passing and a failing case."""

from dataclasses import replace
from datetime import date

import numpy as np

from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.application.validation.assay_rules import (
    AssayAboveBoundRule,
    AssayUnitConfusionRule,
    NegativeAssayValueRule,
)
from porphyry_geomodel.application.validation.collar_rules import CollarOutsidePermitRule
from porphyry_geomodel.application.validation.core_rules import (
    DensityBoundsRule,
    RecoveryBoundsRule,
)
from porphyry_geomodel.application.validation.date_rules import (
    ReceivedBeforeDrilledRule,
    ReportedBeforeReceivedRule,
)
from porphyry_geomodel.application.validation.interval_rules import SampleLengthOutlierRule
from porphyry_geomodel.application.validation.survey_rules import (
    AzimuthJumpRule,
    DipEnvelopeRule,
    DoglegSeverityRule,
    SurveyBeyondDepthRule,
)
from porphyry_geomodel.application.validation.thresholds import ValidationThresholds
from porphyry_geomodel.domain.core_records import CoreRun, DensityMeasurement
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar, SurveyStation
from porphyry_geomodel.domain.validation import DefectType, Severity
from tests.unit.application.fakes import clean_database, with_assay

T = ValidationThresholds()


def _with_surveys(db: DrillholeDatabase, hole_id: str, *stations: tuple[float, float, float]):
    kept = tuple(s for s in db.surveys if s.hole_id != hole_id)
    new = tuple(SurveyStation(hole_id, d, a, p) for d, a, p in stations)
    return replace(db, surveys=kept + new)


# --- survey sanity -----------------------------------------------------------------------------


def test_dogleg_severity_passes_a_straight_hole_and_flags_a_kink() -> None:
    straight = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (30.0, 46.0, -59.0))
    assert DoglegSeverityRule(T).check(straight) == []
    kinked = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (30.0, 45.0, -40.0))
    (issue,) = DoglegSeverityRule(T).check(kinked)
    assert issue.hole_id == "H00"
    assert issue.defect_type is DefectType.DOGLEG_SEVERITY
    assert issue.severity is Severity.WARNING


def test_dogleg_is_normalised_to_30_m() -> None:
    # 4 deg of bend over 60 m is 2 deg per 30 m: inside the limit; over 15 m it is 8 deg per 30 m
    slow = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (60.0, 45.0, -56.0))
    fast = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (15.0, 45.0, -56.0))
    assert DoglegSeverityRule(T).check(slow) == []
    assert len(DoglegSeverityRule(T).check(fast)) == 1


def test_azimuth_jump_flags_a_swing_but_not_across_north_or_near_vertical() -> None:
    across_north = _with_surveys(clean_database(), "H00", (0.0, 359.0, -60.0), (30.0, 2.0, -60.0))
    assert AzimuthJumpRule(T).check(across_north) == []  # 3 deg, not 357
    swing = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (30.0, 120.0, -60.0))
    (issue,) = AzimuthJumpRule(T).check(swing)
    assert issue.defect_type is DefectType.AZIMUTH_JUMP
    steep = _with_surveys(clean_database(), "H00", (0.0, 45.0, -89.0), (30.0, 120.0, -89.0))
    assert AzimuthJumpRule(T).check(steep) == []  # azimuth is not defined near vertical


def test_survey_rules_compare_mine_grid_azimuths_not_readings_in_different_norths() -> None:
    """A hole surveyed by a magnetic tool, then by a north-seeking gyro (spec 004, AC64).

    The raw readings differ by 24 deg (an illustrative offset between the two north references and
    the mine grid); after the azimuth chain on load both sit in the mine grid and agree within half
    a degree. The rules see the converted azimuth, so nothing is raised.
    """
    db = clean_database()
    kept = tuple(s for s in db.surveys if s.hole_id != "H00")
    mag = SurveyStation("H00", 0.0, 45.0, -60.0, azimuth_raw=21.0, north_ref_raw="MAG")
    gyro = SurveyStation("H00", 30.0, 45.4, -60.2, azimuth_raw=45.4, north_ref_raw="TRUE")
    mixed = replace(db, surveys=(*kept, mag, gyro))
    assert AzimuthJumpRule(T).check(mixed) == []
    assert DoglegSeverityRule(T).check(mixed) == []


def test_dip_envelope_needs_a_plan_and_flags_a_departure() -> None:
    base = clean_database()
    planned = replace(base.collars[0], plan_dip=-60.0)
    db = replace(base, collars=(planned, *base.collars[1:]))
    assert DipEnvelopeRule(T).check(db) == []  # -60 and -59 are inside +-10
    off = _with_surveys(db, "H00", (0.0, 45.0, -60.0), (10.0, 45.0, -45.0))
    (issue,) = DipEnvelopeRule(T).check(off)
    assert issue.defect_type is DefectType.DIP_OUTSIDE_ENVELOPE
    assert DipEnvelopeRule(T).check(_with_surveys(base, "H00", (0.0, 45.0, -20.0))) == []


def test_station_deeper_than_the_hole_is_an_error() -> None:
    assert SurveyBeyondDepthRule().check(clean_database()) == []
    deep = _with_surveys(clean_database(), "H00", (0.0, 45.0, -60.0), (25.0, 45.0, -60.0))
    (issue,) = SurveyBeyondDepthRule().check(deep)
    assert issue.severity is Severity.ERROR
    assert issue.hole_id == "H00"


# --- assay range and units ---------------------------------------------------------------------


def test_negative_values_are_flagged_unless_they_are_coded_sentinels() -> None:
    assert NegativeAssayValueRule().check(clean_database()) == []
    db = with_assay(clean_database(), 2, cu_pct=-0.2)
    (issue,) = NegativeAssayValueRule().check(db)
    assert issue.key == db.assays[2].sample_id
    # a sentinel is parsed to a flag and no value, so it is not a negative number
    from porphyry_geomodel.domain.drillhole import ValueFlag

    coded = with_assay(clean_database(), 2, cu_pct=None, cu_flag=ValueFlag.SENTINEL)
    assert NegativeAssayValueRule().check(coded) == []


def test_cu_and_au_above_the_bound_are_flagged() -> None:
    assert AssayAboveBoundRule(T).check(clean_database()) == []
    db = with_assay(clean_database(), 1, cu_pct=2500.0)  # ppm entered in a % column
    db = with_assay(db, 2, au_ppm=450.0)  # ppb entered in a g/t column
    issues = AssayAboveBoundRule(T).check(db)
    assert {i.key for i in issues} == {db.assays[1].sample_id, db.assays[2].sample_id}


def test_a_batch_in_the_wrong_unit_is_flagged_even_below_the_bound() -> None:
    base = clean_database()
    assert AssayUnitConfusionRule(T).check(base) == []
    low = ValidationThresholds(batch_min_samples=5, batch_median_ratio_max=100.0)
    # every assay of one hole moves into batch B9 at 1000 times the grade
    changed = tuple(
        replace(a, batch_id="B9", au_ppm=a.au_ppm * 1000.0) if a.hole_id == "H01" else a
        for a in base.assays
    )
    (issue,) = AssayUnitConfusionRule(low).check(replace(base, assays=changed))
    assert issue.key == "B9"
    assert issue.defect_type is DefectType.ASSAY_UNIT_CONFUSION


# --- dates -------------------------------------------------------------------------------------


def test_reported_before_received_is_an_error() -> None:
    ok = with_assay(
        clean_database(), 0, received_on=date(2024, 3, 1), reported_on=date(2024, 3, 20)
    )
    assert ReportedBeforeReceivedRule().check(ok) == []
    bad = with_assay(ok, 0, reported_on=date(2024, 2, 1))
    (issue,) = ReportedBeforeReceivedRule().check(bad)
    assert issue.severity is Severity.ERROR
    assert issue.key == bad.assays[0].sample_id


def test_received_before_drilled_uses_the_collar_date_and_skips_holes_without_one() -> None:
    base = clean_database()
    dated = replace(base.collars[0], drilled_on=date(2024, 5, 1))
    db = replace(base, collars=(dated, *base.collars[1:]))
    early = with_assay(db, 0, received_on=date(2024, 4, 1))  # assay 0 belongs to H00
    (issue,) = ReceivedBeforeDrilledRule().check(early)
    assert issue.hole_id == "H00"
    late = with_assay(db, 0, received_on=date(2024, 5, 20))
    assert ReceivedBeforeDrilledRule().check(late) == []
    undated = with_assay(base, 0, received_on=date(2020, 1, 1))  # no drilled_on: nothing to test
    assert ReceivedBeforeDrilledRule().check(undated) == []


# --- sample length -----------------------------------------------------------------------------


def test_sample_length_outlier_is_relative_to_the_hole() -> None:
    base = clean_database()
    assert SampleLengthOutlierRule(T).check(base) == []
    a = base.assays[3]
    long = with_assay(base, 3, to_m=a.from_m + 9.0)
    (issue,) = SampleLengthOutlierRule(T).check(long)
    assert issue.defect_type is DefectType.SAMPLE_LENGTH_OUTLIER
    short = with_assay(base, 3, to_m=a.from_m + 0.2)
    assert len(SampleLengthOutlierRule(T).check(short)) == 1
    reversed_ = with_assay(base, 3, from_m=a.to_m, to_m=a.from_m)
    assert SampleLengthOutlierRule(T).check(reversed_) == []  # reported by the from/to rule


# --- core ---------------------------------------------------------------------------------------


def test_recovery_and_rqd_bounds() -> None:
    base = clean_database()
    ok = replace(base, core_runs=(CoreRun("H00", 0.0, 3.0, 95.0, 80.0),))
    assert RecoveryBoundsRule().check(ok) == []
    over = replace(base, core_runs=(CoreRun("H00", 0.0, 3.0, 104.0, 80.0),))
    assert len(RecoveryBoundsRule().check(over)) == 1
    rqd = replace(base, core_runs=(CoreRun("H00", 0.0, 3.0, 70.0, 80.0),))
    assert len(RecoveryBoundsRule().check(rqd)) == 1  # RQD cannot exceed recovery


def test_density_bounds() -> None:
    base = clean_database()
    ok = replace(base, densities=(DensityMeasurement("H00", 0.0, 0.3, 2.7, "ARCH"),))
    assert DensityBoundsRule(T).check(ok) == []
    for value in (0.27, 27.0):  # a decimal slip either way
        bad = replace(base, densities=(DensityMeasurement("H00", 0.0, 0.3, value, "ARCH"),))
        assert len(DensityBoundsRule(T).check(bad)) == 1


# --- collars outside the permit ---------------------------------------------------------------


def _inside_square(x, y):  # type: ignore[no-untyped-def]
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    return (x >= 0.0) & (x <= 300.0) & (y >= 0.0) & (y <= 300.0)


def test_collars_outside_the_permit_are_flagged_and_no_permit_means_no_check() -> None:
    base = clean_database()
    assert (
        CollarOutsidePermitRule(_inside_square).check(base) == []
    )  # holes sit on 0..240 x 0..160, the square is 0..300
    moved = replace(base.collars[3], x=900.0)
    db = replace(base, collars=(*base.collars[:3], moved, *base.collars[4:]))
    issues = CollarOutsidePermitRule(_inside_square).check(db)
    assert [i.hole_id for i in issues] == [moved.hole_id]
    assert CollarOutsidePermitRule(None).check(db) == []
    dup = replace(base, collars=(*db.collars, Collar(moved.hole_id, 905.0, 0.0, 1400.0, 20.0)))
    assert len(CollarOutsidePermitRule(_inside_square).check(dup)) == 1  # a hole is reported once


# --- wiring ------------------------------------------------------------------------------------


def test_default_rules_are_distinct_and_the_clean_database_stays_clean() -> None:
    rules = default_rules(permit=_inside_square)
    types = [r.defect_type for r in rules]
    assert len(types) == len(set(types))
    assert {
        DefectType.DOGLEG_SEVERITY,
        DefectType.COLLAR_OUTSIDE_PERMIT,
        DefectType.RECEIVED_BEFORE_DRILLED,
    } <= set(types)
    db = clean_database()
    assert [i for r in rules for i in r.check(db)] == []


def test_the_settings_defaults_equal_the_rule_defaults() -> None:
    from porphyry_geomodel.interfaces.validation_settings import ValidationSettings

    assert ValidationSettings().thresholds() == ValidationThresholds()
