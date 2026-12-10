"""Curation of magnetic survey stations disturbed by magnetite (spec 004, AC64)."""

from dataclasses import replace
from datetime import date

import pytest

from porphyry_geomodel.domain.curation import (
    LOW_CONFIDENCE,
    REGISTER_RULES,
    CurationParams,
    curate_database,
)
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import SurveyStation
from porphyry_geomodel.domain.geomagnetic import GeomagneticReference
from tests.unit.application.fakes import clean_database

DAY = date(2025, 3, 1)
REF = GeomagneticReference(DAY, 0.3, -19.2, 42100.0)
PARAMS = CurationParams(magnetic_reference=REF)
GOOD_F, GOOD_DIP = 42110.0, -19.18  # within 300 nT and 0.5 deg of the reference


def _mag(hole: str, depth: float, azimuth: float, field: float, dip: float) -> SurveyStation:
    return SurveyStation(
        hole,
        depth,
        azimuth,
        -60.0,
        instrument="MAG_SS",
        north_ref_raw="MAG",
        azimuth_raw=azimuth,
        survey_date=DAY,
        declination_applied=0.3,
        mag_field_nt=field,
        mag_dip_deg=dip,
    )


def _with_hole_surveys(db: DrillholeDatabase, stations: list[SurveyStation]) -> DrillholeDatabase:
    hole = stations[0].hole_id
    others = tuple(s for s in db.surveys if s.hole_id != hole)
    return replace(db, surveys=others + tuple(stations))


def _stations(result, hole: str) -> list[SurveyStation]:  # type: ignore[no-untyped-def]
    return sorted((s for s in result.database.surveys if s.hole_id == hole), key=lambda s: s.depth)


def test_a_disturbed_station_is_queried_and_interpolated_between_good_ones() -> None:
    db = _with_hole_surveys(
        clean_database(),
        [
            _mag("H01", 0.0, 100.0, GOOD_F, GOOD_DIP),
            _mag("H01", 10.0, 140.0, 43900.0, -21.0),  # magnetite: +1800 nT, dip off by 1.8 deg
            _mag("H01", 20.0, 104.0, GOOD_F, GOOD_DIP),
        ],
    )
    result = curate_database(db, PARAMS)
    s = _stations(result, "H01")
    assert [x.azimuth for x in s] == pytest.approx([100.0, 102.0, 104.0])
    assert s[1].source == "azimuth_interpolated"
    assert s[1].dip == -60.0
    assert s[1].azimuth_raw == 140.0  # the reading is kept for the record
    (action,) = [a for a in result.actions if a.rule == "interpolate_disturbed_magnetic_azimuth"]
    assert action.hole_id == "H01"
    assert "+1800 nT" in action.detail
    owner, _, treatment = REGISTER_RULES["interpolate_disturbed_magnetic_azimuth"]
    assert owner == "survey"
    assert "gyro" in treatment
    assert "H01" not in result.low_confidence_holes


def test_interpolation_crosses_north_the_short_way() -> None:
    db = _with_hole_surveys(
        clean_database(),
        [
            _mag("H02", 0.0, 358.0, GOOD_F, GOOD_DIP),
            _mag("H02", 10.0, 200.0, GOOD_F, -18.0),  # dip off by 1.2 deg
            _mag("H02", 20.0, 4.0, GOOD_F, GOOD_DIP),
        ],
    )
    s = _stations(curate_database(db, PARAMS), "H02")
    assert s[1].azimuth == pytest.approx(1.0)


def test_disturbed_end_stations_hold_the_nearest_good_azimuth() -> None:
    db = _with_hole_surveys(
        clean_database(),
        [
            _mag("H03", 0.0, 90.0, GOOD_F, GOOD_DIP),
            _mag("H03", 10.0, 92.0, GOOD_F, GOOD_DIP),
            _mag("H03", 20.0, 150.0, 41000.0, GOOD_DIP),  # -1100 nT
        ],
    )
    s = _stations(curate_database(db, PARAMS), "H03")
    assert s[2].azimuth == pytest.approx(92.0)


def test_a_hole_with_no_good_station_falls_back_to_its_plan_with_low_confidence() -> None:
    base = clean_database()
    planned = tuple(
        replace(c, plan_azimuth=45.0, plan_dip=-60.0) if c.hole_id == "H04" else c
        for c in base.collars
    )
    db = _with_hole_surveys(
        replace(base, collars=planned),
        [_mag("H04", d, 10.0 * k, 44000.0, -22.0) for k, d in enumerate((0.0, 10.0, 20.0))],
    )
    collar = next(c for c in db.collars if c.hole_id == "H04")
    result = curate_database(db, PARAMS)
    s = _stations(result, "H04")
    assert [x.azimuth for x in s] == pytest.approx([45.0] * 3)
    assert collar.plan_azimuth == 45.0
    assert {x.source for x in s} == {"azimuth_planned"}
    assert "H04" in result.low_confidence_holes
    assert any(
        a.rule == "planned_azimuth_disturbed_survey" and a.hole_id == "H04" for a in result.actions
    )
    assert LOW_CONFIDENCE == "LOW"


def test_gyro_stations_and_unchecked_databases_are_left_alone() -> None:
    gyro = [
        replace(_mag("H05", d, 50.0, 0.0, 0.0), instrument="GYRO_NS", north_ref_raw="TRUE")
        for d in (0.0, 10.0)
    ]
    gyro = [replace(g, mag_field_nt=None, mag_dip_deg=None, declination_applied=None) for g in gyro]
    db = _with_hole_surveys(clean_database(), gyro)
    result = curate_database(db, PARAMS)
    assert [x.source for x in _stations(result, "H05")] == ["measured", "measured"]
    # without a reference field there is nothing to check the readings against
    bad = _with_hole_surveys(clean_database(), [_mag("H06", 0.0, 1.0, 50000.0, 0.0)])
    assert not any(
        a.rule == "interpolate_disturbed_magnetic_azimuth"
        for a in curate_database(bad, CurationParams()).actions
    )
