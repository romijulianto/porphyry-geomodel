"""Minimum-curvature desurvey: vertical, straight inclined, analytic circular arc (AC5)."""

import math

import numpy as np
import pytest

from porphyry_geomodel.domain.desurvey import desurvey

COLLAR = (100.0, 200.0, 1450.0)


def test_vertical_hole_goes_straight_down() -> None:
    trace = desurvey(COLLAR, [0.0, 50.0, 100.0], [0.0, 0.0, 0.0], [-90.0, -90.0, -90.0])
    pos = trace.positions_at(np.array([0.0, 25.0, 100.0, 130.0]))
    expected = np.array(
        [[100, 200, 1450], [100, 200, 1425], [100, 200, 1350], [100, 200, 1320]], dtype=float
    )
    assert np.allclose(pos, expected, atol=1e-9)


def test_straight_inclined_hole_is_a_straight_line() -> None:
    az, dip = 30.0, -60.0
    trace = desurvey(COLLAR, [0.0, 30.0, 60.0], [az] * 3, [dip] * 3)
    depth = 77.0
    h = depth * math.cos(math.radians(dip))
    expected = [
        COLLAR[0] + h * math.sin(math.radians(az)),
        COLLAR[1] + h * math.cos(math.radians(az)),
        COLLAR[2] + depth * math.sin(math.radians(dip)),
    ]
    assert np.allclose(trace.positions_at(np.array([depth]))[0], expected, atol=1e-9)


def test_analytic_circular_arc_within_one_centimetre() -> None:
    """A hole building from vertical towards east on a circle of radius R is exact."""
    radius = 120.0
    stations = np.arange(0.0, 151.0, 50.0)
    theta = stations / radius  # angle away from vertical
    dips = -(90.0 - np.degrees(theta))
    trace = desurvey(COLLAR, stations, np.full_like(stations, 90.0), dips)
    depths = np.array([0.0, 12.5, 37.3, 50.0, 88.8, 149.9])
    t = depths / radius
    expected = np.column_stack(
        [
            COLLAR[0] + radius * (1 - np.cos(t)),
            np.full_like(t, COLLAR[1]),
            COLLAR[2] - radius * np.sin(t),
        ]
    )
    assert np.max(np.abs(trace.positions_at(depths) - expected)) < 0.01


def test_matches_numerical_integration_of_the_interpolated_tangent() -> None:
    depths = np.array([0.0, 30.0, 60.0, 90.0])
    az = np.array([40.0, 45.0, 52.0, 50.0])
    dip = np.array([-60.0, -58.5, -57.0, -57.5])
    trace = desurvey(COLLAR, depths, az, dip)
    pos = trace.positions_at(np.array([30.0, 60.0, 90.0]))
    # Midpoint rule over a dense grid of tangents slerped between stations.
    ds = 0.001
    s = np.arange(ds / 2, 90.0, ds)
    v = np.empty((len(s), 3))
    for i, d in enumerate(s):
        k = min(int(d // 30), 2)
        t = (d - depths[k]) / 30.0
        v1, v2 = _unit(az[k], dip[k]), _unit(az[k + 1], dip[k + 1])
        w = np.arccos(np.clip(v1 @ v2, -1, 1))
        v[i] = (np.sin((1 - t) * w) * v1 + np.sin(t * w) * v2) / np.sin(w)
    ref = np.array(COLLAR) + np.cumsum(v, axis=0) * ds
    for target, idx in zip(pos, [29999, 59999, 89999], strict=True):
        assert np.allclose(target, ref[idx], atol=0.005)


def _unit(az: float, dip: float) -> np.ndarray:
    a, inc = math.radians(az), math.radians(90.0 + dip)
    return np.array([math.sin(inc) * math.sin(a), math.sin(inc) * math.cos(a), -math.cos(inc)])


def test_depth_beyond_last_station_extrapolates_straight() -> None:
    trace = desurvey(COLLAR, [0.0, 30.0], [90.0, 90.0], [-45.0, -45.0])
    p = trace.positions_at(np.array([30.0, 60.0]))
    assert np.allclose(
        p[1] - p[0], 30.0 * np.array([math.cos(math.pi / 4), 0, -math.sin(math.pi / 4)])
    )


def test_rejects_unsorted_or_empty_stations() -> None:
    with pytest.raises(ValueError, match="at least one"):
        desurvey(COLLAR, [], [], [])
    with pytest.raises(ValueError, match="increasing"):
        desurvey(COLLAR, [30.0, 0.0], [0.0, 0.0], [-60.0, -60.0])


def test_matches_the_textbook_minimum_curvature_formulas() -> None:
    """Independent implementation of the standard station-to-station equations.

    DL = acos(cos(I2 - I1) - sin I1 sin I2 (1 - cos(A2 - A1))), RF = 2/DL tan(DL/2),
    dN = dMD/2 (sin I1 cos A1 + sin I2 cos A2) RF, dE likewise with sin A, dTVD with cos I.
    I is the inclination from vertical, A the azimuth.
    """
    md = np.array([0.0, 100.0, 250.0])
    inc = np.radians([20.0, 35.0, 52.0])
    azi = np.radians([30.0, 55.0, 80.0])
    north = east = tvd = 0.0
    expected = []
    for k in range(2):
        i1, i2, a1, a2 = inc[k], inc[k + 1], azi[k], azi[k + 1]
        dl = math.acos(math.cos(i2 - i1) - math.sin(i1) * math.sin(i2) * (1 - math.cos(a2 - a1)))
        rf = 2.0 / dl * math.tan(dl / 2.0)
        half = (md[k + 1] - md[k]) / 2.0 * rf
        north += half * (math.sin(i1) * math.cos(a1) + math.sin(i2) * math.cos(a2))
        east += half * (math.sin(i1) * math.sin(a1) + math.sin(i2) * math.sin(a2))
        tvd += half * (math.cos(i1) + math.cos(i2))
        expected.append((east, north, -tvd))
    trace = desurvey((0.0, 0.0, 0.0), md, np.degrees(azi), np.degrees(inc) - 90.0)
    got = trace.positions_at(md[1:])
    assert np.allclose(got, np.array(expected) * [1, 1, 1], atol=1e-9)
