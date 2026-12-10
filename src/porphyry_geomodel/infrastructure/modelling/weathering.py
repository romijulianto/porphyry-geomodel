"""Topography and weathering surfaces by documented interpolation of logged contacts.

The weathering profile is parallel to topography (leached cap over oxide over supergene over
hypogene), but its thickness changes over the mineralised core, so a single GemPy scalar field
(whose surfaces would all share one shape) is the wrong tool. Instead each weathering base is
modelled as a smooth *vertical depth below topography*, ``d(x, y)``, interpolated from the logged
contacts with a thin-plate-spline radial basis function. The three bases are forced to be
non-decreasing in depth, so the zones can never cross. The topography itself is the same kind of
interpolation of the collar elevations.
"""

from collections.abc import Mapping

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import RBFInterpolator

from porphyry_geomodel.domain.structural import AIR, WEATHERING_CODES

Array = NDArray[np.float64]


class RbfSurface:
    """A scalar function of plan position, fitted to scattered values (thin-plate spline)."""

    def __init__(self, xy: Array, values: Array, smoothing: float = 0.5) -> None:
        """Fit; with fewer than three points the surface is constant (their mean)."""
        self._const: float | None = None
        self._centre = xy.mean(axis=0) if len(xy) else np.zeros(2)
        if len(xy) < 4:
            self._const = float(values.mean()) if len(values) else 0.0
            return
        self._rbf = RBFInterpolator(
            xy - self._centre, values, kernel="thin_plate_spline", smoothing=smoothing, degree=1
        )

    def __call__(self, xy: Array) -> Array:
        """Evaluate at plan positions ``(n, 2)``."""
        if self._const is not None:
            return np.full(len(xy), self._const)
        return np.asarray(self._rbf(xy - self._centre), dtype=float)


class WeatheringProfile:
    """Topography plus three ordered depth surfaces that give the weathering zone of any point."""

    def __init__(
        self,
        collars: Array,
        bases: Mapping[str, Array],
        topography_smoothing: float = 0.5,
        depth_smoothing: float = 5.0,
    ) -> None:
        """Fit the topography to collar (x, y, z) and each base to its logged contact points."""
        self.topography = RbfSurface(collars[:, :2], collars[:, 2], topography_smoothing)
        self._depth: dict[str, RbfSurface] = {}
        for zone in WEATHERING_CODES[:-1]:
            pts = bases.get(zone)
            if pts is None or len(pts) == 0:
                self._depth[zone] = RbfSurface(np.zeros((0, 2)), np.zeros(0))
                continue
            depth = np.maximum(self.topography(pts[:, :2]) - pts[:, 2], 0.0)
            self._depth[zone] = RbfSurface(pts[:, :2], depth, depth_smoothing)

    def base_depths(self, xy: Array) -> Array:
        """Vertical depth of the base of leached, oxide and supergene zones, ``(n, 3)``, ordered."""
        d = np.column_stack([self._depth[z](xy) for z in WEATHERING_CODES[:-1]])
        return np.maximum.accumulate(np.maximum(d, 0.0), axis=1)

    def base_elevation(self, zone: str, xy: Array) -> Array:
        """Elevation (RL) of the base of ``zone`` (``LCH``, ``OXD`` or ``SUP``)."""
        k = WEATHERING_CODES.index(zone)
        return self.topography(xy) - self.base_depths(xy)[:, k]

    def codes(self, xyz: Array) -> NDArray[np.int8]:
        """Weathering codes at points; ``AIR`` above topography."""
        xy = xyz[:, :2]
        topo = self.topography(xy)
        depth = topo - xyz[:, 2]
        bases = self.base_depths(xy)
        zone = (depth[:, None] >= bases).sum(axis=1).astype(np.int8)  # 0 leached .. 3 hypogene
        return np.where(depth < 0.0, np.int8(AIR), zone).astype(np.int8)
