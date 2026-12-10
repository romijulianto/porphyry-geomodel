"""PyprojCrsChain: round trip below 1 mm and the named legacy-datum operation (AC18)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.crs_chain import PyprojCrsChain

T = MineGridTransform(10000, 20000, 790000, 9540000, 27.0)


@pytest.fixture(scope="module")
def chain() -> PyprojCrsChain:
    return PyprojCrsChain(9490)


def test_mine_utm_wgs84_round_trip_below_one_millimetre(chain: PyprojCrsChain) -> None:
    rng = np.random.default_rng(1)
    x = rng.uniform(9000, 11000, 500)
    y = rng.uniform(19000, 21000, 500)
    e, n = T.to_utm(x, y)
    lon, lat = chain.utm_to_wgs84(e, n)
    e2, n2 = chain.wgs84_to_utm(lon, lat)
    x2, y2 = T.from_utm(e2, n2)
    assert float(np.max(np.hypot(x2 - x, y2 - y))) < 1e-3


def test_fictional_placement_is_inside_utm_zone_50_south(chain: PyprojCrsChain) -> None:
    lon, lat = chain.utm_to_wgs84(np.array([790000.0]), np.array([9540000.0]))
    assert 114.0 < lon[0] < 120.0  # zone 50: 114 E to 120 E
    assert -10.0 < lat[0] < 0.0  # southern hemisphere


def test_legacy_operation_is_named_with_stated_accuracy(chain: PyprojCrsChain) -> None:
    op = chain.legacy_operation()
    assert "ID74 to DGN95" in op.name
    assert "DGN95 to SRGI2013" in op.name
    assert "EPSG:9472" in op.authority_code
    assert op.target_crs == "SRGI2013"
    assert op.accuracy_m == pytest.approx(3.2)


def test_legacy_datum_shift_is_tens_of_metres_and_inverts_exactly(chain: PyprojCrsChain) -> None:
    e, n = np.array([790500.0, 791200.0]), np.array([9540300.0, 9539800.0])
    le, ln = chain.utm_to_legacy(e, n)
    back_e, back_n = chain.legacy_to_utm(le, ln)
    assert float(np.max(np.hypot(back_e - e, back_n - n))) < 1e-3
    naive_e, naive_n = chain.naive_legacy_to_utm(le, ln)
    shift = np.hypot(naive_e - e, naive_n - n)
    assert np.all(shift > 10.0)
    assert np.all(shift < 100.0)


def test_project_crs_is_srgi2013_utm_zone_50s(chain: PyprojCrsChain) -> None:
    assert chain.utm_epsg == 9490
    assert chain.geographic_epsg == 9470


def test_geographic_conversion_is_the_pure_projection(chain: PyprojCrsChain) -> None:
    lon, lat = chain.utm_to_geographic(np.array([270000.0]), np.array([9780000.0]))
    assert lon[0] == pytest.approx(114.93226, abs=2e-5)
    assert lat[0] == pytest.approx(-1.98910, abs=2e-5)
    e, n = chain.geographic_to_utm(lon, lat)
    assert float(np.hypot(e[0] - 270000.0, n[0] - 9780000.0)) < 1e-6


def test_wgs84_differs_from_srgi2013_by_the_stated_datum_operation(chain: PyprojCrsChain) -> None:
    e, n = np.array([270000.0]), np.array([9780000.0])
    lon_s, lat_s = chain.utm_to_geographic(e, n)
    lon_w, lat_w = chain.utm_to_wgs84(e, n)
    metres = float(np.hypot((lon_w[0] - lon_s[0]) * 111_320.0, (lat_w[0] - lat_s[0]) * 110_574.0))
    assert 0.05 < metres < 0.5  # about 0.18 m at the site
