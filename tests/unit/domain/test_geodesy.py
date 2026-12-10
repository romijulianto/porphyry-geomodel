"""DMS formatting and planar area."""

import pytest

from porphyry_geomodel.domain.geodesy import (
    from_dms,
    planar_area,
    square_metres_to_hectares,
    to_dms,
)


def test_dms_formats_hemispheres() -> None:
    assert to_dms(-4.5, is_latitude=True, decimals=1) == "4°30'00.0\"S"
    assert to_dms(119.25, is_latitude=False, decimals=2) == "119°15'00.00\"E"
    assert to_dms(-119.25, is_latitude=False, decimals=0) == "119°15'00\"W"


def test_dms_carries_rounded_seconds_into_the_minute() -> None:
    assert to_dms(10 + 59 / 60 + 59.9996 / 3600, is_latitude=True, decimals=3) == (
        "11°00'00.000\"N"
    )


@pytest.mark.parametrize("value", [-4.157353, 119.612085, 0.0, -0.000278])
def test_dms_round_trip(value: float) -> None:
    text = to_dms(value, is_latitude=True, decimals=4)
    assert from_dms(text) == pytest.approx(value, abs=2e-8)


def test_planar_area_of_rectangle_in_either_order() -> None:
    assert planar_area([0, 400, 400, 0], [0, 0, 250, 250]) == pytest.approx(100000.0)
    assert planar_area([0, 0, 400, 400], [0, 250, 250, 0]) == pytest.approx(100000.0)
    assert square_metres_to_hectares(100000.0) == pytest.approx(10.0)
