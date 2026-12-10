"""Azimuth chain: instrument -> true -> UTM grid -> mine grid (and back)."""

import pytest

from porphyry_geomodel.domain.azimuth import (
    AzimuthChain,
    InstrumentKind,
    NorthReference,
    normalize_azimuth,
)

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


# --- north references of a delivered reading (spec 004, AC64) ------------------------------------


@pytest.mark.parametrize(
    ("ref", "declination", "expected"),
    [
        # MAG 315.000 + 0.286 = 315.286 true, - 0.0718 = 315.2142 grid, - 27 = 288.2142 mine
        (NorthReference.MAG, 0.286, 288.2142),
        # 2024 survey date: the declination of the survey date, not today's (0.342 deg)
        (NorthReference.MAG, 0.342, 288.2702),
        (NorthReference.TRUE, None, 287.9282),
        (NorthReference.GRID, None, 288.0),
        (NorthReference.MINE, None, 315.0),
    ],
)
def test_reference_to_mine_with_known_values(
    ref: NorthReference, declination: float | None, expected: float
) -> None:
    assert CHAIN.reference_to_mine(315.0, ref, declination) == pytest.approx(expected, abs=1e-9)


def test_magnetic_reading_without_a_declination_is_refused() -> None:
    with pytest.raises(ValueError, match="declination"):
        CHAIN.reference_to_mine(315.0, NorthReference.MAG, None)


@pytest.mark.parametrize("ref", list(NorthReference))
@pytest.mark.parametrize("mine", [0.0, 12.5, 287.9, 359.99])
def test_mine_to_reference_inverts(ref: NorthReference, mine: float) -> None:
    decl = 0.342 if ref is NorthReference.MAG else None
    reading = CHAIN.mine_to_reference(mine, ref, decl)
    assert CHAIN.reference_to_mine(reading, ref, decl) == pytest.approx(mine, abs=1e-9)


def test_north_reference_codes_are_the_database_codes() -> None:
    assert [r.value for r in NorthReference] == ["MAG", "TRUE", "GRID", "MINE"]
