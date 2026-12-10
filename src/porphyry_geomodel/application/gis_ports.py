"""Ports of the GIS, database, standards, targeting and field use cases (``typing.Protocol``)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class LegacyOperation:
    """A named coordinate operation from a legacy datum to WGS 84 and its stated accuracy."""

    name: str
    authority_code: str
    accuracy_m: float
    source_crs: str
    target_crs: str


class GeographicConverter(Protocol):
    """UTM <-> WGS 84 <-> legacy datum conversions (projection library adapter)."""

    @property
    def utm_epsg(self) -> int:
        """EPSG code of the project UTM zone."""
        ...

    def utm_to_wgs84(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Project UTM coordinates to longitude, latitude (EPSG:4326)."""
        ...

    def wgs84_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        """Inverse of ``utm_to_wgs84``."""
        ...

    def legacy_operation(self) -> LegacyOperation:
        """The named operation used for legacy-datum coordinates."""
        ...

    def legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Legacy-datum projected coordinates to project UTM through the named operation."""
        ...

    def utm_to_legacy(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Inverse of ``legacy_to_utm``."""
        ...

    def naive_legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Datum-unaware shortcut: treat legacy numbers as already being on the UTM datum."""
        ...


class ReportFileSink(Protocol):
    """Persists a text report."""

    def write(self, name: str, text: str) -> Path:
        """Write ``text`` as ``name`` and return the path."""
        ...
