"""Ports of the GIS, database, standards, targeting and field use cases (``typing.Protocol``)."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.domain.composite import Composite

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


@dataclass(frozen=True)
class GeochemSample:
    """A surface sample (soil or rock chip) in mine-grid coordinates; concentrations by column."""

    sample_id: str
    sample_type: str
    collected_on: str
    x: float
    y: float
    z_rl: float
    values: dict[str, float]
    lith_code: str = ""
    alteration: str = ""
    weathering: str = ""


@dataclass(frozen=True)
class MagReading:
    """One ground magnetic reading (residual total field, nT) in mine-grid coordinates."""

    line_id: str
    station_id: str
    x: float
    y: float
    z_rl: float
    tmi_nt: float


class SurfaceSurveySource(Protocol):
    """Loads the synthetic surface surveys."""

    def soil(self) -> list[GeochemSample]:
        """Soil samples."""
        ...

    def rockchip(self) -> list[GeochemSample]:
        """Rock-chip samples."""
        ...

    def magnetics(self) -> list[MagReading]:
        """Ground magnetic readings."""
        ...


class CompositeSource(Protocol):
    """Loads the located composites written by the compositing step."""

    def load(self) -> Sequence[Composite]:
        """All composites (located and capped)."""
        ...


class LayerPublisher(Protocol):
    """Writes layers to a project store (GeoPackage, PostGIS...)."""

    def publish(self, layers: Sequence[LayerData]) -> None:
        """Create or replace each layer by name, with its metadata."""
        ...


@dataclass(frozen=True)
class LayerInfo:
    """What a store says about one layer: name, geometry type (``None`` for tables), CRS, fields."""

    name: str
    geometry_type: str | None
    epsg: int | None
    fields: tuple[str, ...]
    n_features: int = 0


class GeoPackageInspector(Protocol):
    """Reads the structure of a GeoPackage without loading its features."""

    def layers(self, path: Path) -> list[LayerInfo]:
        """Every user layer and table."""
        ...

    def metadata(self, path: Path) -> dict[str, dict[str, object]]:
        """The ``meta_layer`` rows by layer name (empty when the table is absent)."""
        ...

    def distinct_values(self, path: Path, layer: str, field: str) -> set[str]:
        """Distinct non-empty text values of one field."""
        ...
