"""``ShapelyOverlayMeasure``: polygon intersections in UTM, areas as geodesic hectares."""

from collections.abc import Sequence

import numpy as np
from pyproj import Transformer
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from porphyry_geomodel.application.gis_ports import GeodesicArea, GeographicConverter
from porphyry_geomodel.application.overlay_ports import Ring


class ShapelyOverlayMeasure:
    """Adapter implementing the ``OverlapMeasure`` port."""

    def __init__(self, converter: GeographicConverter, geodesic: GeodesicArea) -> None:
        """Rings are intersected on the UTM grid, then measured on the ellipsoid."""
        self._conv, self._geod = converter, geodesic

    def _polygons(self, geom: BaseGeometry) -> list[Polygon]:
        if geom.is_empty:
            return []
        if isinstance(geom, Polygon):
            return [geom]
        return [p for part in getattr(geom, "geoms", []) for p in self._polygons(part)]

    def _ha(self, geom: BaseGeometry) -> float:
        total = 0.0
        for poly in self._polygons(geom):
            x, y = np.array(poly.exterior.coords).T
            lon, lat = self._conv.utm_to_geographic(x, y)
            area = self._geod.area_m2(lon, lat)
            for hole in poly.interiors:
                hx, hy = np.array(hole.coords).T
                hlon, hlat = self._conv.utm_to_geographic(hx, hy)
                area -= self._geod.area_m2(hlon, hlat)
            total += area
        return total / 10_000.0

    def geometry_ha(self, geom: BaseGeometry) -> float:
        """Geodesic area of any polygonal shapely geometry in project UTM (holes subtracted)."""
        return self._ha(geom)

    def area_ha(self, ring: Ring) -> float:
        """Geodesic area of one ring."""
        return self._ha(Polygon(ring))

    def overlap_ha(self, ring: Ring, other: Ring) -> float:
        """Geodesic area of the intersection."""
        return self._ha(Polygon(ring).intersection(Polygon(other)))

    def outside_ha(self, ring: Ring, others: Sequence[Ring]) -> float:
        """Geodesic area of ``ring`` outside the union of ``others``."""
        union = unary_union([Polygon(o) for o in others])
        return self._ha(Polygon(ring).difference(union))


class ParcelReprojector:
    """Quote parcel rings from a national grid (for example TM-3) on the project UTM grid."""

    def __init__(self, source_epsg: int, utm_epsg: int) -> None:
        """Both CRS are EPSG codes; the operation is the one PROJ selects for the area."""
        self._tf = Transformer.from_crs(source_epsg, utm_epsg, always_xy=True)

    def ring_to_utm(self, ring: Ring) -> tuple[tuple[float, float], ...]:
        """Reproject one ring, metres."""
        xs, ys = self._tf.transform([p[0] for p in ring], [p[1] for p in ring])
        return tuple(zip((float(x) for x in xs), (float(y) for y in ys), strict=True))
