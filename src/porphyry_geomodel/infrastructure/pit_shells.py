"""Pit shells and the GIS constraints on them, with shapely (spec 005 AC85-AC86, ADR-0027).

``ShapelyPitConstraints`` brings each constraint polygon from the project UTM grid into the mine
grid through the fitted similarity transform (straight edges stay straight) and flags the plan
columns of the pit grid it touches: any overlap of positive area for a no-go zone, any part
outside for the permit. A column that only touches a zone along an edge is not flagged. The test
is conservative on purpose: a column is the smallest unit the shell can leave out, so a column
that is partly in a protection forest is not mined at all.
"""

from collections.abc import Sequence

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from porphyry_geomodel.application.pit_constraints import (
    ConstraintZone,
    PitConstraint,
    PlanCells,
    Ring,
)
from porphyry_geomodel.domain.crs import MineGridTransform

#: an overlap smaller than this (m2) is a shared edge or a rounding sliver, not an overlap
MIN_OVERLAP_M2 = 0.01


def ring_to_mine(ring: Ring, transform: MineGridTransform) -> Polygon:
    """A UTM ring as a polygon in mine-grid coordinates."""
    pts = np.asarray(ring, dtype=float)
    x, y = transform.from_utm(pts[:, 0], pts[:, 1])
    return Polygon(np.column_stack([x, y]))


def zone_to_mine(zone: ConstraintZone, transform: MineGridTransform) -> BaseGeometry:
    """The union of a constraint's rings in mine-grid coordinates."""
    return shapely.union_all([ring_to_mine(r, transform) for r in zone.rings])


class ShapelyPitConstraints:
    """``PitConstraintSource``: the constraint zones rasterised on the plan of a pit grid."""

    def __init__(
        self,
        zones: Sequence[ConstraintZone],
        transform: MineGridTransform,
        min_overlap_m2: float = MIN_OVERLAP_M2,
    ) -> None:
        """``zones`` in the order they are applied; rings in project UTM metres."""
        self._zones = list(zones)
        self._transform = transform
        self._tol = min_overlap_m2

    def constraints(self, cells: PlanCells) -> list[PitConstraint]:
        """One plan mask per zone, in the order of the zones."""
        xmin, xmax, ymin, ymax = cells.bounds()
        boxes = shapely.box(xmin, ymin, xmax, ymax)
        out = []
        for zone in self._zones:
            area = zone_to_mine(zone, self._transform)
            if zone.mode == "inside":
                touched = shapely.area(shapely.intersection(boxes, area)) > self._tol
            else:
                touched = shapely.area(shapely.difference(boxes, area)) > self._tol
            out.append(PitConstraint(zone.key, zone.label, zone.basis, np.asarray(touched)))
        return out
