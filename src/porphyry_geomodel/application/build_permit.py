"""Use case: a fictional IUP-style permit polygon with a vertex table in DMS and UTM (UC-6)."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.application.gis_model import LayerData, wkt_point, wkt_polygon
from porphyry_geomodel.application.gis_ports import GeodesicArea, GeographicConverter
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.geodesy import (
    planar_area,
    round_to_arcsecond,
    square_metres_to_hectares,
    to_dms,
)


@dataclass(frozen=True)
class PermitVertex:
    """A corner of the permit as quoted in the permit document (WGS 84 to the arc-second)."""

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
    """The permit polygon with both area figures."""

    permit_id: str
    vertices: tuple[PermitVertex, ...]
    area_geodesic_ha: float
    area_planar_ha: float
    perimeter_m: float

    @property
    def difference_pct(self) -> float:
        """Planar (UTM grid) area relative to the geodesic area, in percent."""
        return 100.0 * (self.area_planar_ha - self.area_geodesic_ha) / self.area_geodesic_ha

    def vertex_table_markdown(self) -> str:
        """The vertex table, DMS (WGS 84) and UTM, plus the area comparison."""
        rows = [
            "| Vertex | Longitude (WGS 84) | Latitude (WGS 84) "
            "| Easting (UTM 50S) | Northing (UTM 50S) |",
            "|---|---|---|---|---|",
        ]
        rows += [
            f"| {v.number:02d} | {v.lon_dms} | {v.lat_dms} | {v.easting:,.1f} | {v.northing:,.1f} |"
            for v in self.vertices
        ]
        rows += [
            "",
            f"- Geodesic area (WGS 84 ellipsoid): {self.area_geodesic_ha:,.2f} ha",
            f"- Planar area on the UTM grid: {self.area_planar_ha:,.2f} ha "
            f"({self.difference_pct:+.3f} % against geodesic: UTM grid scale factor)",
            f"- Perimeter (geodesic): {self.perimeter_m:,.0f} m",
            "- FICTIONAL permit on a fictional location; synthetic data.",
        ]
        return "\n".join(rows) + "\n"


class BuildPermit:
    """Design the permit in the mine grid, quote it in WGS 84 arc-seconds, measure it twice."""

    def __init__(
        self,
        transform: MineGridTransform,
        converter: GeographicConverter,
        geodesic: GeodesicArea,
        permit_id: str,
        offsets_mine: Sequence[tuple[float, float]],
    ) -> None:
        """``offsets_mine`` are vertex offsets (east, north) in mine-grid metres from the centre."""
        if len(offsets_mine) < 3:
            raise ValueError("a permit polygon needs at least three vertices")
        self._t, self._conv, self._geod = transform, converter, geodesic
        self._permit_id, self._offsets = permit_id, tuple(offsets_mine)

    def execute(self) -> Permit:
        """Quote each corner to the arc-second, then derive UTM from the quoted corners."""
        t = self._t
        x = np.array([t.mine_e0 + dx for dx, _ in self._offsets])
        y = np.array([t.mine_n0 + dy for _, dy in self._offsets])
        e, n = t.to_utm(x, y)
        lon, lat = self._conv.utm_to_wgs84(e, n)
        lon_q = np.array([round_to_arcsecond(v) for v in lon])
        lat_q = np.array([round_to_arcsecond(v) for v in lat])
        e_q, n_q = self._conv.wgs84_to_utm(lon_q, lat_q)
        vertices = tuple(
            PermitVertex(i + 1, float(lo), float(la), float(ee), float(nn))
            for i, (lo, la, ee, nn) in enumerate(zip(lon_q, lat_q, e_q, n_q, strict=True))
        )
        return Permit(
            permit_id=self._permit_id,
            vertices=vertices,
            area_geodesic_ha=square_metres_to_hectares(self._geod.area_m2(lon_q, lat_q)),
            area_planar_ha=square_metres_to_hectares(planar_area(e_q, n_q)),
            perimeter_m=self._geod.perimeter_m(lon_q, lat_q),
        )


def permit_layers(permit: Permit, utm_epsg: int) -> list[LayerData]:
    """``permit_boundary_pl`` and ``permit_vertex_pt`` in the project UTM CRS."""
    ring = [(v.easting, v.northing) for v in permit.vertices]
    boundary = LayerData(
        name="permit_boundary_pl",
        geometry_type="Polygon",
        epsg=utm_epsg,
        title="Fictional IUP-style exploration permit boundary",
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
        title="Permit vertices (WGS 84 quoted to the arc-second)",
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
