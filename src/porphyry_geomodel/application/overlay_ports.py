"""Port of the overlap analysis: polygon measures in hectares (``typing.Protocol``)."""

from collections.abc import Sequence
from typing import Protocol

Ring = Sequence[tuple[float, float]]


class OverlapMeasure(Protocol):
    """Geodesic areas of polygons and of their intersections; rings are project-UTM metres."""

    def area_ha(self, ring: Ring) -> float:
        """Geodesic area of one polygon, hectares."""
        ...

    def overlap_ha(self, ring: Ring, other: Ring) -> float:
        """Geodesic area of the intersection of two polygons, hectares."""
        ...

    def outside_ha(self, ring: Ring, others: Sequence[Ring]) -> float:
        """Geodesic area of ``ring`` not covered by the union of ``others``, hectares."""
        ...
