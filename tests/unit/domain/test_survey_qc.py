"""Magnetic survey QC: disturbed stations and azimuth interpolation (spec 004, AC64)."""

import pytest

from porphyry_geomodel.domain.geomagnetic import FieldValue
from porphyry_geomodel.domain.survey_qc import (
    MagneticQcLimits,
    field_departure,
    interpolate_azimuths,
)

REF = FieldValue(declination_deg=0.3, inclination_deg=-19.0, total_field_nt=42080.0)
LIMITS = MagneticQcLimits(total_field_nt=300.0, dip_deg=0.5)


def test_clean_station_passes() -> None:
    d = field_departure(42100.0, -19.1, REF, LIMITS)
    assert d.total_field_nt == pytest.approx(20.0)
    assert d.dip_deg == pytest.approx(-0.1)
    assert not d.disturbed


@pytest.mark.parametrize(("field", "dip"), [(42500.0, -19.0), (42080.0, -18.2), (41700.0, -20.0)])
def test_departure_beyond_either_limit_flags_the_station(field: float, dip: float) -> None:
    assert field_departure(field, dip, REF, LIMITS).disturbed


def test_missing_qc_values_count_as_disturbed() -> None:
    assert field_departure(None, -19.0, REF, LIMITS).disturbed


def test_interpolation_is_linear_in_depth_between_good_stations() -> None:
    out = interpolate_azimuths(
        [0.0, 30.0, 60.0, 90.0], [40.0, 99.0, 99.0, 46.0], [True, False, False, True]
    )
    assert out == pytest.approx([40.0, 42.0, 44.0, 46.0])


def test_interpolation_crosses_north_the_short_way() -> None:
    out = interpolate_azimuths(
        [0.0, 30.0, 60.0, 90.0], [350.0, 0.0, 0.0, 10.0], [True, False, False, True]
    )
    assert out == pytest.approx([350.0, 350.0 + 20.0 / 3.0, (350.0 + 40.0 / 3.0) % 360.0, 10.0])


def test_ends_hold_the_nearest_good_azimuth() -> None:
    out = interpolate_azimuths([0.0, 30.0, 60.0], [1.0, 12.0, 2.0], [False, True, False])
    assert out == pytest.approx([12.0, 12.0, 12.0])


def test_no_good_station_gives_none() -> None:
    assert interpolate_azimuths([0.0, 30.0], [1.0, 2.0], [False, False]) is None
