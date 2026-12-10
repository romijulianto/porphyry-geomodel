"""Azimuth chain: instrument reading -> true -> UTM grid -> mine grid.

Sign conventions (all azimuths clockwise from north, degrees):

- ``declination_deg`` is positive when magnetic north lies east of true north, so
  ``true = magnetic + declination``.
- ``convergence_deg`` is the angle from true north to grid north, positive when grid north lies
  east of true north (pyproj ``meridian_convergence``), so ``grid = true - convergence``.
- ``mine_rotation_deg`` is the azimuth of mine-grid north in the UTM grid, so
  ``mine = grid - mine_rotation``.

A gyro tool north-seeks true north: it needs no declination. A magnetic tool (compass, magnetic
single-shot, fluxgate) needs the declination of the survey date, and in magnetite-rich rock the
local field is distorted well beyond the model value: gyro is preferred there.
"""

from dataclasses import dataclass
from enum import StrEnum


class InstrumentKind(StrEnum):
    """What the survey instrument references."""

    MAGNETIC = "magnetic"
    GYRO = "gyro"


def normalize_azimuth(value: float) -> float:
    """Wrap an azimuth into ``[0, 360)``."""
    return value % 360.0


@dataclass(frozen=True)
class AzimuthChain:
    """The three angles that link an instrument azimuth to the mine grid at one place and date."""

    declination_deg: float
    convergence_deg: float
    mine_rotation_deg: float

    def to_true(self, reading_deg: float, kind: InstrumentKind) -> float:
        """Instrument azimuth to true azimuth."""
        offset = self.declination_deg if kind is InstrumentKind.MAGNETIC else 0.0
        return normalize_azimuth(reading_deg + offset)

    def true_to_grid(self, true_deg: float) -> float:
        """True azimuth to UTM grid azimuth."""
        return normalize_azimuth(true_deg - self.convergence_deg)

    def grid_to_mine(self, grid_deg: float) -> float:
        """UTM grid azimuth to mine-grid azimuth."""
        return normalize_azimuth(grid_deg - self.mine_rotation_deg)

    def instrument_to_mine(self, reading_deg: float, kind: InstrumentKind) -> float:
        """The whole chain, instrument to mine grid."""
        return self.grid_to_mine(self.true_to_grid(self.to_true(reading_deg, kind)))

    def mine_to_instrument(self, mine_deg: float, kind: InstrumentKind) -> float:
        """Inverse of ``instrument_to_mine``: what the instrument should read."""
        grid = normalize_azimuth(mine_deg + self.mine_rotation_deg)
        true = normalize_azimuth(grid + self.convergence_deg)
        offset = self.declination_deg if kind is InstrumentKind.MAGNETIC else 0.0
        return normalize_azimuth(true - offset)
