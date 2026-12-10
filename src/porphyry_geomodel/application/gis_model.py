"""Technology-free description of a GIS layer (name, geometry as WKT, attribute columns, metadata).

A ``LayerData`` is what every store understands: the GeoPackage publisher, the PostGIS loader and
the GeoJSON export all consume the same object, so there is one schema for all of them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

DEFAULT_LICENSE: Final = "CC BY 4.0 (synthetic data)"
ELEVATION_DATUM: Final = (
    "EGM2008 height (EPSG:3855): orthometric height H above the geoid, metres; "
    "with SRGI2013 / UTM zone 50S (EPSG:9490) an ad-hoc compound CRS. "
    "Ellipsoidal h = H + N (N from EGM2008 through PROJ); RL = elevation + 1000 m"
)
SYNTHETIC_SOURCE: Final = "porphyry-geomodel synthetic generator (fictional Bukit Hijau prospect)"


@dataclass(frozen=True)
class LayerData:
    """One layer or attribute table.

    ``geometry_type`` is an OGC name such as ``Point``, ``LineString Z`` or ``Polygon``; an empty
    string marks a table without geometry (``epsg`` is then ``None``).
    """

    name: str
    geometry_type: str
    epsg: int | None
    columns: Mapping[str, Sequence[object]]
    geometries: Sequence[str] | None = None
    title: str = ""
    source: str = SYNTHETIC_SOURCE
    license: str = DEFAULT_LICENSE
    synthetic: bool = True
    vertical_datum: str = ""  # required for layers with a Z coordinate (STD-VDATUM)

    def __post_init__(self) -> None:
        """Columns and geometries must have one entry per feature."""
        sizes = {len(v) for v in self.columns.values()}
        if self.geometries is not None:
            sizes.add(len(self.geometries))
        if len(sizes) > 1:
            raise ValueError(f"{self.name}: columns and geometries differ in length: {sizes}")
        if (self.geometry_type == "") != (self.geometries is None):
            raise ValueError(f"{self.name}: geometry_type and geometries must agree")
        if self.geometry_type and self.epsg is None:
            raise ValueError(f"{self.name}: a spatial layer must declare its EPSG code")

    @property
    def n_features(self) -> int:
        """Number of rows."""
        if self.geometries is not None:
            return len(self.geometries)
        return len(next(iter(self.columns.values()), ()))


def wkt_point(x: float, y: float, z: float | None = None) -> str:
    """Well-known text of a point (3D when ``z`` is given)."""
    return f"POINT Z ({x:.4f} {y:.4f} {z:.4f})" if z is not None else f"POINT ({x:.4f} {y:.4f})"


def wkt_linestring_z(coords: Sequence[tuple[float, float, float]]) -> str:
    """Well-known text of a 3D line."""
    body = ", ".join(f"{x:.4f} {y:.4f} {z:.4f}" for x, y, z in coords)
    return f"LINESTRING Z ({body})"


def wkt_polygon_z(ring: Sequence[tuple[float, float, float]]) -> str:
    """Well-known text of a 3D polygon with one exterior ring (closed automatically)."""
    pts = list(ring)
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return "POLYGON Z ((" + ", ".join(f"{x:.4f} {y:.4f} {z:.4f}" for x, y, z in pts) + "))"


def wkt_polygon(ring: Sequence[tuple[float, float]]) -> str:
    """Well-known text of a polygon with one exterior ring (closed automatically)."""
    pts = list(ring)
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return "POLYGON ((" + ", ".join(f"{x:.4f} {y:.4f}" for x, y in pts) + "))"
