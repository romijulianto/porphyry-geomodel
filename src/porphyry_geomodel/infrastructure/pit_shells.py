"""Pit shells and the GIS constraints on them, with shapely (spec 005 AC85-AC86, ADR-0027).

``ShapelyPitConstraints`` brings each constraint polygon from the project UTM grid into the mine
grid through the fitted similarity transform (straight edges stay straight) and flags the plan
columns of the pit grid it touches: any overlap of positive area for a no-go zone, any part
outside for the permit. A column that only touches a zone along an edge is not flagged. The test
is conservative on purpose: a column is the smallest unit the shell can leave out, so a column
that is partly in a protection forest is not mined at all.

``ShapelyFootprintGeometry`` draws a shell footprint (the union of its columns) and measures it
against the same zones; ``NpzPitShellSource`` reads the shells the resource report wrote.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import shapely
from numpy.typing import NDArray
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    ConstraintZone,
    PitConstraint,
    PitGridGeometry,
    PlanCells,
    Ring,
)
from porphyry_geomodel.application.pit_layers import PitShellMasks
from porphyry_geomodel.domain.constraint_layers import ring_to_mine_grid
from porphyry_geomodel.domain.crs import MineGridTransform

#: an overlap smaller than this (m2) is a shared edge or a rounding sliver, not an overlap
MIN_OVERLAP_M2 = 0.01


def ring_to_mine(ring: Ring, transform: MineGridTransform) -> Polygon:
    """A UTM ring as a polygon in mine-grid coordinates (the transform of the mine-grid export)."""
    return Polygon(ring_to_mine_grid(np.asarray(ring, dtype=float), transform))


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


def _utm_rings(zone: ConstraintZone) -> BaseGeometry:
    return shapely.union_all([Polygon(r) for r in zone.rings])


class ShapelyFootprintGeometry:
    """``FootprintGeometry``: union of pit columns in the mine grid, drawn in project UTM.

    The mine grid is a similarity of the UTM grid, so the union is formed in the mine grid and
    its vertices are transformed; ``measure_ha`` gives the area of a UTM geometry in hectares
    (geodesic in the pipeline).
    """

    def __init__(
        self, transform: MineGridTransform, measure_ha: Callable[[BaseGeometry], float]
    ) -> None:
        """``measure_ha`` measures a shapely geometry in project UTM, hectares."""
        self._transform = transform
        self._measure = measure_ha

    def footprint(self, plan: NDArray[np.bool_], cells: PlanCells) -> str:
        """MultiPolygon WKT of the flagged columns, 4 decimals."""
        xmin, xmax, ymin, ymax = cells.bounds()
        boxes = shapely.box(xmin[plan], ymin[plan], xmax[plan], ymax[plan])
        union = shapely.union_all(boxes)

        def to_utm(xy: NDArray[np.float64]) -> NDArray[np.float64]:
            e, n = self._transform.to_utm(xy[:, 0], xy[:, 1])
            return np.column_stack([e, n])

        utm = shapely.transform(union, to_utm)
        parts = list(utm.geoms) if hasattr(utm, "geoms") else [utm]
        return shapely.to_wkt(MultiPolygon(parts), rounding_precision=4)

    def area_ha(self, wkt: str) -> float:
        """Area of a footprint, hectares."""
        return self._measure(shapely.from_wkt(wkt))

    def overlap_ha(self, wkt: str, zone: ConstraintZone) -> float:
        """Hectares of the footprint inside the zone, or outside it for an ``outside`` zone."""
        shape, area = shapely.from_wkt(wkt), _utm_rings(zone)
        if zone.mode == "inside":
            return self._measure(shapely.intersection(shape, area))
        return self._measure(shapely.difference(shape, area))


class NpzPitShellSource:
    """``PitShellSource``: ``pit_shells.npz`` of the resource report (``pgm report``)."""

    def __init__(self, path: Path) -> None:
        """``path`` of the file; a missing file means the report has not run."""
        self._path = path

    def load(self) -> PitShellMasks | None:
        """The grid, the two shells and the constraint keys applied, or ``None``."""
        if not self._path.exists():
            return None
        with np.load(self._path) as npz:
            grid = PitGridGeometry(
                tuple(float(v) for v in npz["origin"]),  # type: ignore[arg-type]
                tuple(float(v) for v in npz["size"]),  # type: ignore[arg-type]
                tuple(int(v) for v in npz["shape"]),  # type: ignore[arg-type]
                npz["ground"].astype(bool),
            )
            shells = {k: npz[k].astype(bool) for k in (UNCONSTRAINED, CONSTRAINED)}
            order = tuple(str(k) for k in npz["order"]) if "order" in npz else ()
        return PitShellMasks(grid, shells, order)
