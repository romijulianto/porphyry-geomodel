"""Velocity of a point on a rotating plate, v = omega x r (spec 004, AC66)."""

import math

import pytest

from porphyry_geomodel.domain.plate_motion import (
    MAS_TO_RAD,
    EulerPole,
    displacement_m,
    site_velocity,
)

A = 6378137.0


def test_a_spin_about_z_moves_an_equator_point_east() -> None:
    pole = EulerPole(0.0, 0.0, 1.0)  # 1 mas/yr about the z axis
    v = site_velocity(pole, 0.0, 0.0, 0.0)
    assert v.east_m_per_yr == pytest.approx(MAS_TO_RAD * A, rel=1e-12)
    assert v.north_m_per_yr == pytest.approx(0.0, abs=1e-15)


def test_a_spin_about_x_moves_the_point_at_90_east_north() -> None:
    v = site_velocity(EulerPole(1.0, 0.0, 0.0), 90.0, 0.0, 0.0)
    assert v.north_m_per_yr == pytest.approx(MAS_TO_RAD * A, rel=1e-12)
    assert v.east_m_per_yr == pytest.approx(0.0, abs=1e-15)


def test_speed_azimuth_and_displacement() -> None:
    v = site_velocity(EulerPole(0.0, 0.0, 1.0), 0.0, 0.0, 0.0)
    assert v.azimuth_deg == pytest.approx(90.0)
    assert v.speed_m_per_yr == pytest.approx(math.hypot(v.east_m_per_yr, v.north_m_per_yr))
    de, dn = displacement_m(v, 2012.0, 2026.94)
    assert de == pytest.approx(v.east_m_per_yr * 14.94)
    assert dn == pytest.approx(0.0, abs=1e-12)
