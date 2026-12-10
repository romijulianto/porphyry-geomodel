"""Geodesic area and perimeter on the WGS 84 ellipsoid (pyproj ``Geod``)."""

import numpy as np
from numpy.typing import NDArray
from pyproj import Geod

Array = NDArray[np.float64]


class PyprojGeodesicArea:
    """Adapter implementing the ``GeodesicArea`` port."""

    def __init__(self) -> None:
        self._geod = Geod(ellps="WGS84")

    def area_m2(self, lon: Array, lat: Array) -> float:
        """Absolute geodesic area in square metres."""
        area, _ = self._geod.polygon_area_perimeter(lon, lat)
        return abs(float(area))

    def perimeter_m(self, lon: Array, lat: Array) -> float:
        """Geodesic perimeter in metres."""
        _, perimeter = self._geod.polygon_area_perimeter(lon, lat)
        return float(perimeter)
