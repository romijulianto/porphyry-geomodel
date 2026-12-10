"""2D products of an imported surface: plan footprint and elevation contours (mine grid).

The footprint is the union of the triangles projected to plan (shapely); contours are the
intersection of the triangles with horizontal planes, merged into polylines (shapely
``linemerge``). Output is GeoJSON-like (``FeatureCollection``) in mine-grid metres; the CRS chain
to UTM and the GeoPackage wiring happen later in the publication step.
"""

import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import linemerge, unary_union

from porphyry_geomodel.domain.interchange import SurfaceFootprint
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.interop.common import safe_name

Array = NDArray[np.float64]


def _plane_segments(tri: Array, level: float) -> list[tuple[Array, Array]]:
    """Segments where the horizontal plane ``z = level`` cuts each triangle ``(m, 3, 3)``."""
    segments: list[tuple[Array, Array]] = []
    for t in tri:
        z = t[:, 2] - level
        pts = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            if (z[i] < 0 <= z[j]) or (z[j] < 0 <= z[i]):
                s = z[i] / (z[i] - z[j])
                pts.append(t[i, :2] + s * (t[j, :2] - t[i, :2]))
        if len(pts) == 2 and not np.allclose(pts[0], pts[1]):
            segments.append((pts[0], pts[1]))
    return segments


class ShapelyFootprintBuilder:
    """``FootprintBuilder`` using shapely."""

    def build(self, mesh: SurfaceMesh, contour_interval_m: float) -> SurfaceFootprint:
        """Footprint rings and contours at multiples of the interval."""
        tri = mesh.vertices[mesh.faces]
        polygons = [Polygon(t[:, :2]) for t in tri if abs(Polygon(t[:, :2]).area) > 1e-9]
        union = unary_union([p.buffer(0) for p in polygons])
        parts = list(union.geoms) if isinstance(union, MultiPolygon) else [union]
        rings = tuple(np.asarray(p.exterior.coords, dtype=float) for p in parts if not p.is_empty)
        z0, z1 = float(mesh.vertices[:, 2].min()), float(mesh.vertices[:, 2].max())
        first = np.ceil(z0 / contour_interval_m) * contour_interval_m
        contours = []
        for level in np.arange(first, z1, contour_interval_m):
            lines = [LineString([a, b]) for a, b in _plane_segments(tri, float(level))]
            if not lines:
                continue
            merged = linemerge(lines)
            geoms = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
            contours.append((float(level), tuple(np.asarray(g.coords, dtype=float) for g in geoms)))
        return SurfaceFootprint(mesh.name, rings, tuple(contours), float(union.area))


class GeoJsonFootprintStore:
    """``FootprintStore`` writing ``<name>_footprint.geojson`` and ``<name>_contours.geojson``."""

    def __init__(self, directory: Path) -> None:
        """Write into ``directory``."""
        self._dir = directory

    def save(self, footprint: SurfaceFootprint) -> Path:
        """Write both files and return the footprint path."""
        self._dir.mkdir(parents=True, exist_ok=True)
        crs = {"type": "name", "properties": {"name": "local mine grid (metres)"}}
        base = safe_name(footprint.name)
        poly = {
            "type": "FeatureCollection",
            "crs": crs,
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": footprint.name, "area_m2": round(footprint.area_m2, 1)},
                    "geometry": {"type": "Polygon", "coordinates": [r.tolist()]},
                }
                for r in footprint.footprint
            ],
        }
        lines = {
            "type": "FeatureCollection",
            "crs": crs,
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": footprint.name, "elevation_rl": level},
                    "geometry": {"type": "LineString", "coordinates": ln.tolist()},
                }
                for level, parts in footprint.contours
                for ln in parts
            ],
        }
        path = self._dir / f"{base}_footprint.geojson"
        path.write_text(json.dumps(poly) + "\n", encoding="utf-8", newline="\n")
        (self._dir / f"{base}_contours.geojson").write_text(
            json.dumps(lines) + "\n", encoding="utf-8", newline="\n"
        )
        return path


class GeoJsonFootprintSource:
    """``ImportedSurfaceSource``: reads back what ``GeoJsonFootprintStore`` wrote (mine grid)."""

    def __init__(self, directory: Path, surface: str) -> None:
        """Read ``<surface>_footprint.geojson`` and ``<surface>_contours.geojson`` below ``directory``."""
        self._dir = directory
        self._name = surface

    def load(self) -> SurfaceFootprint | None:
        """The footprint and contours, or ``None`` when the import step has not written them."""
        base = safe_name(self._name)
        foot_path = self._dir / f"{base}_footprint.geojson"
        line_path = self._dir / f"{base}_contours.geojson"
        if not (foot_path.exists() and line_path.exists()):
            return None
        foot = json.loads(foot_path.read_text(encoding="utf-8"))
        lines = json.loads(line_path.read_text(encoding="utf-8"))
        rings = tuple(
            np.asarray(f["geometry"]["coordinates"][0], dtype=float) for f in foot["features"]
        )
        area = float(sum(f["properties"].get("area_m2", 0.0) for f in foot["features"][:1]))
        by_level: dict[float, list[Array]] = {}
        for f in lines["features"]:
            level = float(f["properties"]["elevation_rl"])
            by_level.setdefault(level, []).append(
                np.asarray(f["geometry"]["coordinates"], dtype=float)
            )
        contours = tuple((level, tuple(parts)) for level, parts in sorted(by_level.items()))
        return SurfaceFootprint(self._name, rings, contours, area)
