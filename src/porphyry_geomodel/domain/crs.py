"""Mine grid <-> UTM similarity transform (pure maths, no projection library).

The mine grid is a local grid: a rotation, a false origin and a vertical offset (RL = elevation
plus ``rl_offset``). It is tied to the UTM grid by one reference point known in both systems.

Convention: the mine-grid north axis points to the azimuth ``rotation_deg`` measured clockwise
from UTM grid north. A mine-grid vector ``(dx, dy)`` therefore maps to the UTM vector
``scale * (dx cos(t) + dy sin(t), -dx sin(t) + dy cos(t))`` with ``t = rotation_deg``.
"""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class MineGridTransform:
    """2D similarity transform plus a vertical offset between the mine grid and UTM.

    ``scale`` is the ground-to-grid factor (1.0 means mine-grid metres equal UTM grid metres).
    """

    mine_e0: float
    mine_n0: float
    utm_e0: float
    utm_n0: float
    rotation_deg: float
    rl_offset: float = 1000.0
    scale: float = 1.0

    def __post_init__(self) -> None:
        """Reject a degenerate scale."""
        if not self.scale > 0.0:
            raise ValueError("scale must be positive")

    def _cs(self) -> tuple[float, float]:
        t = math.radians(self.rotation_deg)
        return math.cos(t), math.sin(t)

    def to_utm(self, x: ArrayLike, y: ArrayLike) -> tuple[Array, Array]:
        """Mine-grid (x, y) to UTM (easting, northing)."""
        dx = np.asarray(x, dtype=float) - self.mine_e0
        dy = np.asarray(y, dtype=float) - self.mine_n0
        c, s = self._cs()
        return (
            self.utm_e0 + self.scale * (dx * c + dy * s),
            self.utm_n0 + self.scale * (-dx * s + dy * c),
        )

    def from_utm(self, easting: ArrayLike, northing: ArrayLike) -> tuple[Array, Array]:
        """UTM (easting, northing) to mine-grid (x, y); exact inverse of ``to_utm``."""
        de = (np.asarray(easting, dtype=float) - self.utm_e0) / self.scale
        dn = (np.asarray(northing, dtype=float) - self.utm_n0) / self.scale
        c, s = self._cs()
        return self.mine_e0 + de * c - dn * s, self.mine_n0 + de * s + dn * c

    def rl_to_elevation(self, rl: ArrayLike) -> Array:
        """Reduced level (mine datum) to elevation above the vertical datum."""
        return np.asarray(rl, dtype=float) - self.rl_offset

    def elevation_to_rl(self, elevation: ArrayLike) -> Array:
        """Elevation above the vertical datum to reduced level."""
        return np.asarray(elevation, dtype=float) + self.rl_offset

    def azimuth_to_utm(self, mine_azimuth_deg: ArrayLike) -> Array:
        """A mine-grid azimuth expressed as a UTM grid azimuth (degrees, 0..360)."""
        return (np.asarray(mine_azimuth_deg, dtype=float) + self.rotation_deg) % 360.0
