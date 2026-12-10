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

A delivered survey reading names its north reference (``NorthReference``): ``MAG`` needs the
declination of the survey date, ``TRUE`` (a north-seeking gyro) needs none, ``GRID`` is already on
the UTM grid and ``MINE`` on the mine grid.
"""

from dataclasses import dataclass
from enum import StrEnum


class InstrumentKind(StrEnum):
    """What the survey instrument references."""

    MAGNETIC = "magnetic"
    GYRO = "gyro"


class NorthReference(StrEnum):
    """North that a delivered azimuth refers to (the ``north_ref`` code of the survey table)."""

    MAG = "MAG"
    TRUE = "TRUE"
    GRID = "GRID"
    MINE = "MINE"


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

    def _offset_to_mine(self, ref: NorthReference, declination_deg: float | None) -> float:
        """Angle added to a reading in ``ref`` to give the mine-grid azimuth."""
        if ref is NorthReference.MINE:
            return 0.0
        offset = -self.mine_rotation_deg
        if ref is NorthReference.GRID:
            return offset
        offset -= self.convergence_deg
        if ref is NorthReference.TRUE:
            return offset
        if declination_deg is None:
            raise ValueError("a magnetic (MAG) reading needs the declination of its survey date")
        return offset + declination_deg

    def reference_to_mine(
        self, reading_deg: float, ref: NorthReference, declination_deg: float | None = None
    ) -> float:
        """A delivered reading in its own north reference to the mine grid.

        ``declination_deg`` is the declination of the survey date (east positive); it is required
        for ``MAG`` and ignored otherwise. The chain's own declination is not used here, because a
        reading carries the declination of its own date.
        """
        return normalize_azimuth(reading_deg + self._offset_to_mine(ref, declination_deg))

    def mine_to_reference(
        self, mine_deg: float, ref: NorthReference, declination_deg: float | None = None
    ) -> float:
        """Inverse of ``reference_to_mine``: what a tool referenced to ``ref`` would read."""
        return normalize_azimuth(mine_deg - self._offset_to_mine(ref, declination_deg))
