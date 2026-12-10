"""Reference geomagnetic field at a date and the field a magnetic tool sees (spec 004, AC64/AC67)."""

import math
from datetime import date

import pytest

from porphyry_geomodel.domain.geomagnetic import (
    FieldValue,
    GeomagneticReference,
    apparent_field,
    magnetic_reading,
)

# WMM-2025 at 1.989 S 114.932 E, 0 km, 2026-12-10 (the values configured in gis.azimuth)
REF = GeomagneticReference(
    epoch=date(2026, 12, 10),
    declination_deg=0.286,
    inclination_deg=-18.999,
    total_field_nt=42080.0,
    declination_rate_deg_per_yr=-0.0105,
    inclination_rate_deg_per_yr=7.0 / 60.0,
    total_field_rate_nt_per_yr=-13.4,
)


def test_reference_at_its_own_epoch_is_the_query() -> None:
    f = REF.at(date(2026, 12, 10))
    assert (f.declination_deg, f.inclination_deg, f.total_field_nt) == (0.286, -18.999, 42080.0)


def test_reference_moves_with_the_secular_variation() -> None:
    f = REF.at(date(2024, 2, 1))  # 1043 days = 2.8556 yr earlier
    dt = -1043 / 365.25
    assert f.declination_deg == pytest.approx(0.286 - 0.0105 * dt)
    assert f.inclination_deg == pytest.approx(-18.999 + 7.0 / 60.0 * dt)
    assert f.total_field_nt == pytest.approx(42080.0 - 13.4 * dt)


def test_field_components_match_the_published_ones() -> None:
    # The same query gives H = 39788 nT and Z = -13699 nT (rounded to 1 nT).
    north, east, down = REF.at(REF.epoch).components()
    assert math.hypot(north, east) == pytest.approx(39788.0, abs=1.0)
    assert down == pytest.approx(-13699.0, abs=1.0)
    assert east == pytest.approx(198.0, abs=1.0)


def test_no_disturbance_leaves_the_field_unchanged() -> None:
    f = REF.at(REF.epoch)
    g = apparent_field(f, (0.0, 0.0, 0.0))
    assert g.declination_deg == pytest.approx(f.declination_deg, abs=1e-12)
    assert g.inclination_deg == pytest.approx(f.inclination_deg, abs=1e-12)
    assert g.total_field_nt == pytest.approx(f.total_field_nt, abs=1e-9)


def test_an_east_disturbance_swings_magnetic_north_east() -> None:
    flat = FieldValue(declination_deg=0.0, inclination_deg=0.0, total_field_nt=40000.0)
    g = apparent_field(flat, (0.0, 400.0, 0.0))  # (north, east, down) nT
    assert g.declination_deg == pytest.approx(math.degrees(math.atan2(400.0, 40000.0)))
    assert g.total_field_nt == pytest.approx(math.hypot(40000.0, 400.0))
    assert g.inclination_deg == pytest.approx(0.0, abs=1e-12)


def test_a_vertical_disturbance_changes_the_dip_and_the_total_field() -> None:
    flat = FieldValue(declination_deg=0.0, inclination_deg=0.0, total_field_nt=40000.0)
    g = apparent_field(flat, (0.0, 0.0, -1000.0))  # upward
    assert g.inclination_deg == pytest.approx(math.degrees(math.atan2(-1000.0, 40000.0)))
    assert g.declination_deg == pytest.approx(0.0, abs=1e-12)


def test_magnetic_reading_is_true_azimuth_minus_apparent_declination() -> None:
    assert magnetic_reading(100.0, 0.286) == pytest.approx(99.714)
    assert magnetic_reading(0.1, 0.286) == pytest.approx(359.814)
