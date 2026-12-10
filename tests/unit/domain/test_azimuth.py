"""Azimuth chain: instrument -> true -> UTM grid -> mine grid (and back)."""

import pytest

from porphyry_geomodel.domain.azimuth import AzimuthChain, InstrumentKind, normalize_azimuth

# East declination 0.286 deg, grid convergence +0.0718 deg (true north lies west of grid north),
# mine grid rotated 27 deg clockwise from UTM grid north.
CHAIN = AzimuthChain(declination_deg=0.286, convergence_deg=0.0718, mine_rotation_deg=27.0)


def test_normalize_wraps_into_0_360() -> None:
    assert normalize_azimuth(-10.0) == pytest.approx(350.0)
    assert normalize_azimuth(370.0) == pytest.approx(10.0)
    assert normalize_azimuth(360.0) == 0.0


def test_magnetic_reading_gains_the_east_declination() -> None:
    assert CHAIN.to_true(100.0, InstrumentKind.MAGNETIC) == pytest.approx(100.286)


def test_gyro_reading_is_already_true_north() -> None:
    assert CHAIN.to_true(100.0, InstrumentKind.GYRO) == pytest.approx(100.0)


def test_true_to_grid_subtracts_convergence() -> None:
    assert CHAIN.true_to_grid(100.0) == pytest.approx(100.0 - 0.0718)


def test_grid_to_mine_subtracts_the_mine_rotation() -> None:
    assert CHAIN.grid_to_mine(127.0) == pytest.approx(100.0)


def test_full_chain_with_known_values() -> None:
    # magnetic 100.000 -> true 100.286 -> grid 100.2142 -> mine 73.2142
    assert CHAIN.instrument_to_mine(100.0, InstrumentKind.MAGNETIC) == pytest.approx(73.2142)
    # gyro 100.000 -> true 100 -> grid 99.9282 -> mine 72.9282
    assert CHAIN.instrument_to_mine(100.0, InstrumentKind.GYRO) == pytest.approx(72.9282)


@pytest.mark.parametrize("kind", list(InstrumentKind))
@pytest.mark.parametrize("reading", [0.0, 1.0, 90.0, 179.9, 270.0, 359.5])
def test_chain_inverts(kind: InstrumentKind, reading: float) -> None:
    mine = CHAIN.instrument_to_mine(reading, kind)
    assert CHAIN.mine_to_instrument(mine, kind) == pytest.approx(reading % 360.0, abs=1e-9)


def test_wraps_around_north() -> None:
    assert CHAIN.instrument_to_mine(10.0, InstrumentKind.GYRO) == pytest.approx(
        normalize_azimuth(10.0 - 0.0718 - 27.0)
    )


def test_magnetic_error_from_ignoring_declination_is_the_declination() -> None:
    wrong = CHAIN.instrument_to_mine(45.0, InstrumentKind.GYRO)
    right = CHAIN.instrument_to_mine(45.0, InstrumentKind.MAGNETIC)
    assert right - wrong == pytest.approx(0.286)
