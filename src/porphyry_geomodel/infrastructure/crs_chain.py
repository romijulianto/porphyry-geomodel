"""``PyprojCrsChain``: UTM <-> WGS 84 <-> legacy Indonesian datum through named PROJ operations."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from pyproj.transformer import TransformerGroup

from porphyry_geomodel.application.gis_ports import LegacyOperation

Array = NDArray[np.float64]

WGS84 = 4326


@dataclass(frozen=True)
class LegacyDatumConfig:
    """The legacy datum and the operation to use (matched by its EPSG operation name)."""

    geographic_epsg: int = 4238  # ID74
    projected_epsg: int = 23890  # ID74 / UTM zone 50S
    operation_name: str = "ID74 to WGS 84 (3)"  # EPSG:1833, 3 m, Indonesia onshore


def _pick(group: TransformerGroup, token: str) -> Transformer:
    for t in group.transformers:
        if token in (t.description or ""):
            return t
    return min(group.transformers, key=lambda t: t.accuracy if t.accuracy >= 0 else 1e9)


class PyprojCrsChain:
    """Adapter implementing the ``GeographicConverter`` port with pyproj (PROJ 9)."""

    def __init__(self, utm_epsg: int = 32750, legacy: LegacyDatumConfig | None = None) -> None:
        """Build every transformer once; the legacy operation is selected by name."""
        self._utm = utm_epsg
        self._legacy = legacy or LegacyDatumConfig()
        lg = self._legacy
        self._to_wgs = Transformer.from_crs(utm_epsg, WGS84, always_xy=True)
        self._from_wgs = Transformer.from_crs(WGS84, utm_epsg, always_xy=True)
        geo = TransformerGroup(lg.geographic_epsg, WGS84, always_xy=True)
        geo_t = _pick(geo, lg.operation_name)
        self._operation = LegacyOperation(
            name=(geo_t.description or lg.operation_name).replace(
                " (with axis order normalized for visualization)", ""
            ),
            authority_code=self._authority(geo_t),
            accuracy_m=float(geo_t.accuracy),
            source_crs=CRS.from_epsg(lg.geographic_epsg).name,
            target_crs="WGS 84",
        )
        token = lg.operation_name
        self._legacy_to_utm = _pick(
            TransformerGroup(lg.projected_epsg, utm_epsg, always_xy=True), token
        )
        self._utm_to_legacy = _pick(
            TransformerGroup(utm_epsg, lg.projected_epsg, always_xy=True), token
        )

    @staticmethod
    def _authority(transformer: Transformer) -> str:
        ident = transformer.to_json_dict().get("id") or {}
        if ident:
            return f"{str(ident.get('authority', '')).replace('DERIVED_FROM(EPSG)', 'EPSG')}:{ident.get('code', '')}"
        return "n/a"

    @property
    def utm_epsg(self) -> int:
        """EPSG code of the project UTM zone."""
        return self._utm

    def utm_to_wgs84(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """UTM to longitude, latitude."""
        lon, lat = self._to_wgs.transform(easting, northing)
        return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)

    def wgs84_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        """Longitude, latitude to UTM."""
        e, n = self._from_wgs.transform(lon, lat)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def legacy_operation(self) -> LegacyOperation:
        """The named operation and its stated accuracy."""
        return self._operation

    def legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """ID74 / UTM zone 50S to WGS 84 / UTM zone 50S through the named operation."""
        e, n = self._legacy_to_utm.transform(easting, northing)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def utm_to_legacy(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Inverse of ``legacy_to_utm``."""
        e, n = self._utm_to_legacy.transform(easting, northing)
        return np.asarray(e, dtype=float), np.asarray(n, dtype=float)

    def naive_legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """The datum-unaware shortcut: same numbers, WGS 84 datum (a mistake shown for contrast)."""
        return np.asarray(easting, dtype=float), np.asarray(northing, dtype=float)
