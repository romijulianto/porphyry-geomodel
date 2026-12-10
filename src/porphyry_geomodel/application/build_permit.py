"""Use case: a fictional WIUP/IUP-style permit polygon, DMS vertex table on SRGI2013 (UC-6)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.application.gis_model import LayerData, wkt_point, wkt_polygon
from porphyry_geomodel.application.gis_ports import GeodesicArea, GeographicConverter
from porphyry_geomodel.domain.geodesy import (
    planar_area,
    square_metres_to_hectares,
    to_dms,
)


@dataclass(frozen=True)
class PermitVertex:
    """A corner of the permit as quoted in the permit document (SRGI2013, whole arc-seconds)."""

    number: int
    lon: float
    lat: float
    easting: float
    northing: float

    @property
    def lon_dms(self) -> str:
        """Longitude as degrees, minutes, seconds."""
        return to_dms(self.lon, is_latitude=False, decimals=0)

    @property
    def lat_dms(self) -> str:
        """Latitude as degrees, minutes, seconds."""
        return to_dms(self.lat, is_latitude=True, decimals=0)


@dataclass(frozen=True)
class Permit:
    """The permit polygon (WIUP style) with both area figures.

    ``outline_utm`` is the grid ring with intermediate points on every edge, so that the sides
    follow the parallels and meridians instead of cutting across them.
    """

    permit_id: str
    vertices: tuple[PermitVertex, ...]
    area_geodesic_ha: float
    area_planar_ha: float
    perimeter_m: float
    outline_utm: tuple[tuple[float, float], ...] = ()
    outline_lonlat: tuple[tuple[float, float], ...] = ()

    @property
    def difference_pct(self) -> float:
        """Planar (UTM grid) area relative to the geodesic area, in percent."""
        return 100.0 * (self.area_planar_ha - self.area_geodesic_ha) / self.area_geodesic_ha

    @property
    def edges_follow_graticule(self) -> bool:
        """True when every side runs along a parallel or a meridian (WIUP practice)."""
        n = len(self.vertices)
        return all(
            self.vertices[i].lon == self.vertices[(i + 1) % n].lon
            or self.vertices[i].lat == self.vertices[(i + 1) % n].lat
            for i in range(n)
        )

    def vertex_table_markdown(self) -> str:
        """The vertex table (DMS on SRGI2013, UTM) plus the area figures."""
        rows = [
            "| Vertex | Longitude (SRGI2013) | Latitude (SRGI2013) "
            "| Easting (SRGI2013 / UTM 50S) | Northing (SRGI2013 / UTM 50S) |",
            "|---|---|---|---|---|",
        ]
        rows += [
            f"| {v.number:02d} | {v.lon_dms} | {v.lat_dms} | {v.easting:,.1f} | {v.northing:,.1f} |"
            for v in self.vertices
        ]
        rows += [
            "",
            f"- Area (geodesic, ellipsoid): {self.area_geodesic_ha:,.2f} ha",
            f"- Area on the UTM grid: {self.area_planar_ha:,.2f} ha "
            f"({self.difference_pct:+.3f} % against geodesic: UTM grid scale factor)",
            f"- Perimeter (geodesic): {self.perimeter_m:,.0f} m",
            "- Sides run along parallels and meridians; corners are quoted to the arc-second "
            "(WIUP practice). The coordinate and map format of a real permit follows the current "
            "ESDM rules (verify); PP 96/2021 as amended is the framework regulation for WIUP.",
            "- FICTIONAL permit on a fictional location; synthetic data.",
        ]
        return "\n".join(rows) + "\n"


def densify_ring(
    corners: Sequence[tuple[float, float]], step_m: float
) -> list[tuple[float, float]]:
    """Insert points on each edge (linear in longitude and latitude), about ``step_m`` apart."""
    out: list[tuple[float, float]] = []
    n = len(corners)
    for i in range(n):
        (lo0, la0), (lo1, la1) = corners[i], corners[(i + 1) % n]
        length = math.hypot(
            (lo1 - lo0) * 111_320.0 * math.cos(math.radians(0.5 * (la0 + la1))),
            (la1 - la0) * 110_574.0,
        )
        k = max(1, math.ceil(length / step_m))
        out.extend((lo0 + (lo1 - lo0) * j / k, la0 + (la1 - la0) * j / k) for j in range(k))
    return out


class BuildPermit:
    """Quote the corners to the arc-second on SRGI2013, measure the area twice."""

    def __init__(
        self,
        converter: GeographicConverter,
        geodesic: GeodesicArea,
        permit_id: str,
        corners_lonlat: Sequence[tuple[float, float]],
        densify_m: float = 50.0,
    ) -> None:
        """``corners_lonlat`` are SRGI2013 decimal degrees; sides join them along the graticule."""
        if len(corners_lonlat) < 3:
            raise ValueError("a permit polygon needs at least three vertices")
        self._conv, self._geod = converter, geodesic
        self._permit_id, self._corners, self._step = permit_id, tuple(corners_lonlat), densify_m

    def execute(self) -> Permit:
        """Project the corners, densify the edges along the graticule, measure."""
        lon_c = np.array([c[0] for c in self._corners])
        lat_c = np.array([c[1] for c in self._corners])
        e_c, n_c = self._conv.geographic_to_utm(lon_c, lat_c)
        vertices = tuple(
            PermitVertex(i + 1, float(lo), float(la), float(ee), float(nn))
            for i, (lo, la, ee, nn) in enumerate(zip(lon_c, lat_c, e_c, n_c, strict=True))
        )
        ring = densify_ring(self._corners, self._step)
        lon_r = np.array([p[0] for p in ring])
        lat_r = np.array([p[1] for p in ring])
        e_r, n_r = self._conv.geographic_to_utm(lon_r, lat_r)
        return Permit(
            permit_id=self._permit_id,
            vertices=vertices,
            area_geodesic_ha=square_metres_to_hectares(self._geod.area_m2(lon_r, lat_r)),
            area_planar_ha=square_metres_to_hectares(planar_area(e_r, n_r)),
            perimeter_m=self._geod.perimeter_m(lon_r, lat_r),
            outline_utm=tuple(zip(e_r.tolist(), n_r.tolist(), strict=True)),
            outline_lonlat=tuple(ring),
        )


def permit_layers(permit: Permit, utm_epsg: int) -> list[LayerData]:
    """``permit_boundary_pl`` and ``permit_vertex_pt`` in the project UTM CRS."""
    ring = list(permit.outline_utm) or [(v.easting, v.northing) for v in permit.vertices]
    boundary = LayerData(
        name="permit_boundary_pl",
        geometry_type="Polygon",
        epsg=utm_epsg,
        title="Fictional IUP/WIUP-style exploration permit boundary (SRGI2013)",
        columns={
            "permit_id": [permit.permit_id],
            "n_vertices": [len(permit.vertices)],
            "area_ha_geodesic": [round(permit.area_geodesic_ha, 3)],
            "area_ha_planar": [round(permit.area_planar_ha, 3)],
            "perimeter_m": [round(permit.perimeter_m, 1)],
        },
        geometries=[wkt_polygon(ring)],
    )
    vertices = LayerData(
        name="permit_vertex_pt",
        geometry_type="Point",
        epsg=utm_epsg,
        title="Permit vertices (SRGI2013, quoted to the arc-second)",
        columns={
            "permit_id": [permit.permit_id] * len(permit.vertices),
            "vertex_no": [v.number for v in permit.vertices],
            "easting_utm": [round(v.easting, 2) for v in permit.vertices],
            "northing_utm": [round(v.northing, 2) for v in permit.vertices],
            "lon_dms": [v.lon_dms for v in permit.vertices],
            "lat_dms": [v.lat_dms for v in permit.vertices],
        },
        geometries=[wkt_point(v.easting, v.northing) for v in permit.vertices],
    )
    return [boundary, vertices]
