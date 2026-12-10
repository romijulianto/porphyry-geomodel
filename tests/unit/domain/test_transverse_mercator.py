"""Hand-coded transverse Mercator (Krueger series): identities and the meridian arc."""

import math

import numpy as np
import pytest

from porphyry_geomodel.domain.transverse_mercator import WGS84, TransverseMercator, utm

UTM50S = utm(50, south=True, ellipsoid=WGS84)


def test_utm_zone_50_south_has_the_published_parameters() -> None:
    assert UTM50S.lon0_deg == 117.0
    assert UTM50S.k0 == 0.9996
    assert (UTM50S.false_easting, UTM50S.false_northing) == (500000.0, 10000000.0)


def test_on_the_central_meridian_easting_is_false_easting_and_convergence_is_zero() -> None:
    e, _n = UTM50S.forward(117.0, -2.0)
    assert e == pytest.approx(500000.0, abs=1e-9)
    assert UTM50S.convergence_deg(117.0, -2.0) == pytest.approx(0.0, abs=1e-12)
    assert UTM50S.point_scale(117.0, 0.0) == pytest.approx(0.9996, abs=1e-12)


def test_the_equator_maps_to_the_false_northing() -> None:
    _, n = UTM50S.forward(115.0, 0.0)
    assert n == pytest.approx(10000000.0, abs=1e-9)


def test_eastings_are_antisymmetric_about_the_central_meridian() -> None:
    e1, n1 = UTM50S.forward(117.0 + 2.1, -1.9)
    e2, n2 = UTM50S.forward(117.0 - 2.1, -1.9)
    assert e1 - 500000.0 == pytest.approx(500000.0 - e2, abs=1e-8)
    assert n1 == pytest.approx(n2, abs=1e-8)
    assert UTM50S.convergence_deg(119.1, -1.9) == pytest.approx(
        -UTM50S.convergence_deg(114.9, -1.9)
    )


def _meridian_arc(lat_deg: float, a: float, f: float) -> float:
    """Meridian distance by numerical integration of the radius of curvature in the meridian."""
    e2 = f * (2 - f)
    phi = np.linspace(0.0, math.radians(lat_deg), 200001)
    m = a * (1 - e2) / (1 - e2 * np.sin(phi) ** 2) ** 1.5
    return float(np.sum((m[1:] + m[:-1]) / 2.0 * np.diff(phi)))


def test_northing_on_the_central_meridian_is_k0_times_the_meridian_arc() -> None:
    a, f = WGS84
    for lat in (-1.989, -7.5, -10.0):
        _, n = UTM50S.forward(117.0, lat)
        assert n - 10000000.0 == pytest.approx(0.9996 * _meridian_arc(lat, a, f), abs=1e-4)


def test_point_scale_grows_with_the_distance_from_the_central_meridian() -> None:
    lon, lat = 114.93226, -1.98910
    k = UTM50S.point_scale(lon, lat)
    # second-order series k0 (1 + l^2 cos^2(phi) (1 + e'^2 cos^2(phi)) / 2)
    _a, f = WGS84
    ep2 = f * (2 - f) / (1 - f) ** 2
    c2 = math.cos(math.radians(lat)) ** 2
    series = 0.9996 * (1 + math.radians(lon - 117.0) ** 2 * c2 * (1 + ep2 * c2) / 2)
    assert k == pytest.approx(series, abs=5e-7)  # the series omits the fourth-order term


def test_a_custom_projection_takes_its_parameters() -> None:
    tm = TransverseMercator(6378137.0, 1 / 298.257223563, 110.0, 1.0, 0.0, 0.0)
    e, n = tm.forward(110.0, 0.0)
    assert (e, n) == pytest.approx((0.0, 0.0), abs=1e-9)
