"""``ShapelyPermitContainment``: is a mine-grid position inside the permit polygon (UTM)?"""

from collections.abc import Sequence

import numpy as np
import shapely
from numpy.typing import NDArray
from shapely.geometry import Polygon

from porphyry_geomodel.domain.crs import MineGridTransform


class ShapelyPermitContainment:
    """Callable adapter for ``CollarOutsidePermitRule``: mine-grid in, UTM test, boolean out."""

    def __init__(
        self, ring_utm: Sequence[tuple[float, float]], transform: MineGridTransform
    ) -> None:
        """``ring_utm`` is the permit outline in project UTM metres."""
        self._polygon = Polygon(ring_utm)
        self._transform = transform

    def __call__(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.bool_]:
        """True where the mine-grid position lies in the permit (the boundary counts as inside)."""
        e, n = self._transform.to_utm(x, y)
        return np.asarray(shapely.covers(self._polygon, shapely.points(e, n)), dtype=bool)
