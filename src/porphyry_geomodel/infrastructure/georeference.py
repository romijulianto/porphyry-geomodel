"""``SiteGeoreference``: delivered collars and readings to the mine grid, and back (AC64, AC65).

It combines the fitted mine-grid transform and the azimuth chain (domain), the geoid through PROJ
and the inverse projection that locates each collar on the geoid grid. The meridian convergence
is the value at the reference point of the mine grid: across the 1.2 km of the prospect it
changes by about 0.0004 deg, far below the reading resolution of a survey tool.
"""

from collections.abc import Sequence

import numpy as np

from porphyry_geomodel.application.geodesy_ports import GeoidModel
from porphyry_geomodel.application.gis_ports import GeographicConverter
from porphyry_geomodel.domain.azimuth import AzimuthChain, NorthReference
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.georeference import (
    CollarPosition,
    collar_fix_to_mine,
    mine_to_collar_fix,
)


class SiteGeoreference:
    """Adapter implementing the ``RawGeoreference`` port (and its inverse, for the generator)."""

    def __init__(
        self,
        transform: MineGridTransform,
        convergence_deg: float,
        geoid: GeoidModel,
        converter: GeographicConverter,
    ) -> None:
        """Wire the fitted transform, the site convergence, the geoid and the projection."""
        self._t = transform
        self._geoid = geoid
        self._conv = converter
        self.chain = AzimuthChain(0.0, convergence_deg, transform.rotation_deg)

    @property
    def transform(self) -> MineGridTransform:
        """The fitted mine-grid transform."""
        return self._t

    def undulations(self, easting: Sequence[float], northing: Sequence[float]) -> list[float]:
        """Geoid undulation N at each projected position."""
        lon, lat = self._conv.utm_to_geographic(
            np.asarray(easting, dtype=float), np.asarray(northing, dtype=float)
        )
        return [
            self._geoid.undulation(float(a), float(b)).undulation_m
            for a, b in zip(np.atleast_1d(lon), np.atleast_1d(lat), strict=True)
        ]

    def collars_to_mine(
        self,
        easting: Sequence[float],
        northing: Sequence[float],
        ellipsoidal_height_m: Sequence[float],
    ) -> list[CollarPosition]:
        """Mine grid through the fitted Helmert transform, RL through ``H = h - N``."""
        und = self.undulations(easting, northing)
        return [
            CollarPosition(*collar_fix_to_mine(e, n, h, u, self._t), u)
            for e, n, h, u in zip(easting, northing, ellipsoidal_height_m, und, strict=True)
        ]

    def mines_to_fix(
        self, x: Sequence[float], y: Sequence[float], rl: Sequence[float]
    ) -> tuple[list[float], list[float], list[float], list[float]]:
        """Easting, northing, ellipsoidal height and N of mine-grid positions (for the generator)."""
        e, n = self._t.to_utm(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        e_list, n_list = [float(v) for v in e], [float(v) for v in n]
        und = self.undulations(e_list, n_list)
        h = [
            mine_to_collar_fix(xi, yi, ri, ui, self._t)[2]
            for xi, yi, ri, ui in zip(x, y, rl, und, strict=True)
        ]
        return e_list, n_list, h, und

    def azimuth_to_mine(
        self, reading_deg: float, north_ref: NorthReference, declination_deg: float | None
    ) -> float:
        """A reading in its own north reference to the mine grid (``AzimuthChain``)."""
        return self.chain.reference_to_mine(reading_deg, north_ref, declination_deg)

    def mine_to_reference(
        self, mine_deg: float, north_ref: NorthReference, declination_deg: float | None
    ) -> float:
        """What a tool referenced to ``north_ref`` reads for a mine-grid azimuth."""
        return self.chain.mine_to_reference(mine_deg, north_ref, declination_deg)
