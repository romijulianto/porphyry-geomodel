"""Collar positions as the surveyor delivers them -> mine grid and RL (spec 004, AC65)."""

import pytest

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.georeference import collar_fix_to_mine, mine_to_collar_fix

T = MineGridTransform(
    10000.0, 20000.0, 270000.0, 9780000.0, 27.0, rl_offset=1000.0, scale=1.0001766
)


def test_reference_point_maps_to_the_mine_origin_and_h_minus_n_gives_rl() -> None:
    # h = 497.717 m on the ellipsoid, N = +47.667 m: H = 450.050 m, RL = 1450.050 m
    x, y, rl = collar_fix_to_mine(270000.0, 9780000.0, 497.717, 47.667, T)
    assert (x, y) == pytest.approx((10000.0, 20000.0), abs=1e-9)
    assert rl == pytest.approx(1450.050, abs=1e-9)


def test_known_offset_rotated_and_scaled_by_hand() -> None:
    # 100 m mine north -> UTM vector 100 * 1.0001766 * (sin 27, cos 27)
    import math

    s, t = 1.0001766, math.radians(27.0)
    e, n = 270000.0 + 100 * s * math.sin(t), 9780000.0 + 100 * s * math.cos(t)
    x, y, rl = collar_fix_to_mine(e, n, 47.667, 47.667, T)
    assert (x, y) == pytest.approx((10000.0, 20100.0), abs=1e-9)
    assert rl == pytest.approx(1000.0)


@pytest.mark.parametrize(
    ("x", "y", "rl"), [(9300.0, 19500.0, 1400.0), (10650.25, 20410.75, 1512.33)]
)
def test_round_trip_mine_to_fix_and_back(x: float, y: float, rl: float) -> None:
    e, n, h = mine_to_collar_fix(x, y, rl, 47.6, T)
    assert h == pytest.approx(rl - 1000.0 + 47.6)
    assert collar_fix_to_mine(e, n, h, 47.6, T) == pytest.approx((x, y, rl), abs=1e-9)
