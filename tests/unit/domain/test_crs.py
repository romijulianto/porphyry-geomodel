"""Mine grid <-> UTM similarity transform (pure maths)."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from porphyry_geomodel.domain.crs import MineGridTransform

T = MineGridTransform(
    mine_e0=10000.0,
    mine_n0=20000.0,
    utm_e0=790000.0,
    utm_n0=9540000.0,
    rotation_deg=27.0,
    rl_offset=1000.0,
)


def test_reference_point_maps_to_utm_origin() -> None:
    e, n = T.to_utm(10000.0, 20000.0)
    assert (float(e), float(n)) == (790000.0, 9540000.0)


def test_mine_north_points_to_rotation_azimuth() -> None:
    e0, n0 = T.to_utm(10000.0, 20000.0)
    e1, n1 = T.to_utm(10000.0, 20100.0)
    azimuth = np.degrees(np.arctan2(e1 - e0, n1 - n0)) % 360.0
    assert float(azimuth) == pytest.approx(27.0)
    assert float(T.azimuth_to_utm(0.0)) == pytest.approx(27.0)


def test_rotation_preserves_distances() -> None:
    xa, ya, xb, yb = 10050.0, 20020.0, 9700.0, 19400.0
    ea, na = T.to_utm(xa, ya)
    eb, nb = T.to_utm(xb, yb)
    assert float(np.hypot(ea - eb, na - nb)) == pytest.approx(float(np.hypot(xa - xb, ya - yb)))


def test_scale_factor_scales_distances() -> None:
    scaled = MineGridTransform(10000, 20000, 790000, 9540000, 27.0, scale=0.9996)
    e, n = scaled.to_utm(10100.0, 20000.0)
    assert float(np.hypot(e - 790000.0, n - 9540000.0)) == pytest.approx(99.96)


def test_rl_offset_round_trip() -> None:
    assert float(T.rl_to_elevation(1450.0)) == 450.0
    assert float(T.elevation_to_rl(450.0)) == 1450.0


def test_invalid_scale_rejected() -> None:
    with pytest.raises(ValueError, match="scale"):
        MineGridTransform(0, 0, 0, 0, 0.0, scale=0.0)


@given(
    x=st.floats(min_value=8000, max_value=12000),
    y=st.floats(min_value=18000, max_value=22000),
    rotation=st.floats(min_value=-180, max_value=180),
)
def test_round_trip_is_below_one_millimetre(x: float, y: float, rotation: float) -> None:
    t = MineGridTransform(10000, 20000, 790000, 9540000, rotation)
    e, n = t.to_utm(x, y)
    x2, y2 = t.from_utm(e, n)
    assert float(np.hypot(x2 - x, y2 - y)) < 1e-3
