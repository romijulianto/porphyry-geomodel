"""``PyprojCrsChain``: UTM <-> geographic (project datum) <-> WGS 84 <-> legacy datum via PROJ.

The project CRS is SRGI2013 / UTM zone 50S (EPSG:9490). ``utm_to_geographic`` is the pure inverse
projection to SRGI2013 geographic coordinates (the datum of the permit vertex table);
``utm_to_wgs84`` additionally applies the named datum operation to WGS 84 (web maps, GNSS).
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from pyproj.transformer import TransformerGroup

from porphyry_geomodel.application.gis_ports import LegacyOperation
from porphyry_geomodel.infrastructure.proj_ops import authority, clean_name, is_ballpark

Array = NDArray[np.float64]

WGS84 = 4326
SRGI2013_UTM_50S = 9490


@dataclass(frozen=True)
class LegacyDatumConfig:
    """The legacy datum and the operation to use (matched by its EPSG operation name)."""

    geographic_epsg: int = 4238  # ID74
    projected_epsg: int = 23890  # ID74 / UTM zone 50S
    operation_name: str = "ID74 to DGN95 (1)"  # then DGN95 to SRGI2013 (1): 3.2 m, onshore


def _pick(group: TransformerGroup, token: str) -> Transformer:
    real = [t for t in group.transformers if not is_ballpark(t)] or list(group.transformers)
    for t in real:
        if token in (t.description or ""):
            return t
    return min(real, key=lambda t: t.accuracy if t.accuracy >= 0 else 1e9)


class PyprojCrsChain:
    """Adapter implementing the ``GeographicConverter`` port with pyproj (PROJ 9)."""

    def __init__(
        self, utm_epsg: int = SRGI2013_UTM_50S, legacy: LegacyDatumConfig | None = None
    ) -> None:
        """Build every transformer once; the legacy operation is selected by name."""
        self._utm = utm_epsg
        self._legacy = legacy or LegacyDatumConfig()
        lg = self._legacy
        geographic = CRS.from_epsg(utm_epsg).geodetic_crs
        if geographic is None or geographic.to_epsg() is None:
            raise ValueError(f"EPSG:{utm_epsg} has no registered geodetic CRS")
        self._geo = int(geographic.to_epsg() or 0)
        self._to_geo = Transformer.from_crs(utm_epsg, self._geo, always_xy=True)
        self._from_geo = Transformer.from_crs(self._geo, utm_epsg, always_xy=True)
        self._to_wgs = Transformer.from_crs(utm_epsg, WGS84, always_xy=True)
        self._from_wgs = Transformer.from_crs(WGS84, utm_epsg, always_xy=True)
        geo_t = _pick(
            TransformerGroup(lg.geographic_epsg, self._geo, always_xy=True), lg.operation_name
        )
        self._operation = LegacyOperation(
            name=clean_name(geo_t.description) or lg.operation_name,
            authority_code=authority(geo_t),
            accuracy_m=float(geo_t.accuracy),
            source_crs=CRS.from_epsg(lg.geographic_epsg).name,
            target_crs=CRS.from_epsg(self._geo).name,
        )
        token = lg.operation_name
        self._legacy_to_utm = _pick(
            TransformerGroup(lg.projected_epsg, utm_epsg, always_xy=True), token
        )
        self._utm_to_legacy = _pick(
            TransformerGroup(utm_epsg, lg.projected_epsg, always_xy=True), token
        )

    @property
    def utm_epsg(self) -> int:
        """EPSG code of the project projected CRS."""
        return self._utm

    @property
    def geographic_epsg(self) -> int:
        """EPSG code of the geographic CRS of the project datum (SRGI2013: 9470)."""
        return self._geo

    def utm_to_geographic(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Inverse projection to longitude, latitude of the project datum (no datum shift)."""
        lon, lat = self._to_geo.transform(easting, northing)
        return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)

    def geographic_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        """Longitude, latitude of the project datum to project UTM."""
        e, n = self._from_geo.transform(lon, lat)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def utm_to_wgs84(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Project UTM to WGS 84 longitude, latitude (named datum operation applied)."""
        lon, lat = self._to_wgs.transform(easting, northing)
        return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)

    def wgs84_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        """WGS 84 longitude, latitude to project UTM."""
        e, n = self._from_wgs.transform(lon, lat)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def legacy_operation(self) -> LegacyOperation:
        """The named operation and its stated accuracy."""
        return self._operation

    def legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Legacy projected coordinates to project UTM through the named operation."""
        e, n = self._legacy_to_utm.transform(easting, northing)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def utm_to_legacy(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Inverse of ``legacy_to_utm``."""
        e, n = self._utm_to_legacy.transform(easting, northing)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def naive_legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """The datum-unaware shortcut: same numbers, project datum (a mistake shown for contrast)."""
        return np.asarray(easting, dtype=float), np.asarray(northing, dtype=float)
