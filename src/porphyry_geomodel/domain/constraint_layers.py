"""Constraint layers (permit, overlays, targets) moved into the mine grid (spec 005 B, AC88).

A source feature is a polygon ring on SRGI2013 / UTM 50S. In the mine grid it becomes a closed
3D polyline: X, Y through the fitted Helmert transformation, Z = the DTM level (RL) at that
position, so the line lies on the terrain. Only the exterior ring is carried (the synthetic
layers have no holes); a ring is stored open, its closure is implied.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.crs import MineGridTransform

Array = NDArray[np.float64]
Terrain = Callable[[Array, Array], Array]


@dataclass(frozen=True)
class SourceFeature:
    """One polygon of a source layer: id, label and its exterior ring (E, N) on UTM."""

    feature_id: str
    label: str
    ring_utm: Array  # (n, 2), first point not repeated


@dataclass(frozen=True)
class SourceLayer:
    """A named group of source polygons; ``name`` becomes the layer name in every format."""

    name: str
    title: str
    source: str  # where it came from, e.g. the GeoPackage layer
    features: tuple[SourceFeature, ...]


@dataclass(frozen=True)
class ConstraintFeature:
    """A closed 3D polyline in the mine grid (X, Y, RL); the first point is not repeated."""

    feature_id: str
    label: str
    xyz: Array


@dataclass(frozen=True)
class ConstraintLayer:
    """A named layer of closed 3D polylines in the mine grid."""

    name: str
    title: str
    source: str
    features: tuple[ConstraintFeature, ...]

    @property
    def n_vertices(self) -> int:
        """Vertices over all features."""
        return sum(len(f.xyz) for f in self.features)


def ring_to_mine_grid(ring_utm: Array, transform: MineGridTransform) -> Array:
    """A ring (E, N) on the project UTM grid as (X, Y) in the mine grid, shape (n, 2).

    The one place where a surface polygon enters the mine grid: the export here and the pit-shell
    constraints of ADR-0027 (``infrastructure/pit_shells.ring_to_mine``) both call it, so the
    polygons that limit the shell are the polygons the mine-grid deliverables carry.
    """
    pts = np.asarray(ring_utm, dtype=float)
    x, y = transform.from_utm(pts[:, 0], pts[:, 1])
    return np.column_stack([x, y])


def to_mine_grid(
    layers: Sequence[SourceLayer], transform: MineGridTransform, terrain: Terrain
) -> list[ConstraintLayer]:
    """Transform every ring to the mine grid and drape it on the DTM."""
    out = []
    for layer in layers:
        features = []
        for f in layer.features:
            xy = ring_to_mine_grid(f.ring_utm, transform)
            x, y = xy[:, 0], xy[:, 1]
            z = terrain(x, y)
            features.append(ConstraintFeature(f.feature_id, f.label, np.column_stack([x, y, z])))
        out.append(ConstraintLayer(layer.name, layer.title, layer.source, tuple(features)))
    return out


def compare_to_source(
    source: Sequence[SourceLayer],
    back: Sequence[ConstraintLayer],
    written: Sequence[ConstraintLayer],
    transform: MineGridTransform,
) -> tuple[float, float]:
    """Largest horizontal and vertical difference between a read-back and what was meant.

    Horizontal: the read-back X, Y taken to UTM through the inverse of the transformation
    (``to_utm``) against the source ring, metres on the UTM grid. Vertical: read-back Z against
    the Z of the in-memory layer. A missing layer or feature, or a different vertex count, gives
    infinity.
    """
    by_name = {layer.name: layer for layer in back}
    written_by_name = {layer.name: layer for layer in written}
    horizontal = vertical = 0.0
    for layer in source:
        other, meant = by_name.get(layer.name), written_by_name[layer.name]
        if other is None or len(other.features) != len(layer.features):
            return float("inf"), float("inf")
        by_id = {f.feature_id: f for f in other.features}
        meant_by_id = {f.feature_id: f for f in meant.features}
        for f in layer.features:
            g = by_id.get(f.feature_id)
            if g is None or g.xyz.shape != (len(f.ring_utm), 3):
                return float("inf"), float("inf")
            e, n = transform.to_utm(g.xyz[:, 0], g.xyz[:, 1])
            horizontal = max(
                horizontal,
                float(np.abs(e - f.ring_utm[:, 0]).max()),
                float(np.abs(n - f.ring_utm[:, 1]).max()),
            )
            vertical = max(
                vertical, float(np.abs(g.xyz[:, 2] - meant_by_id[f.feature_id].xyz[:, 2]).max())
            )
    return horizontal, vertical
