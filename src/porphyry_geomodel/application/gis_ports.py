"""Ports of the GIS, database, standards, targeting and field use cases (``typing.Protocol``)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.curation import Query

if TYPE_CHECKING:
    from porphyry_geomodel.application.run_targeting import TargetingResult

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
    """UTM <-> geographic (project datum) <-> WGS 84 <-> legacy datum conversions."""

    @property
    def utm_epsg(self) -> int:
        """EPSG code of the project UTM zone."""
        ...

    def utm_to_geographic(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Inverse projection to longitude, latitude of the project datum (SRGI2013), no shift."""
        ...

    def geographic_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        """Longitude, latitude of the project datum to project UTM."""
        ...

    def utm_to_wgs84(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        """Project UTM coordinates to WGS 84 longitude, latitude (EPSG:4326), datum op applied."""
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


@dataclass(frozen=True)
class ExtractRecord:
    """One frozen modelling extract: its name, version, cut-off date and the manifest hashes."""

    name: str
    version: int
    extract_date: date | None
    sha256: str
    n_holes: int
    n_assays: int
    n_low_confidence_holes: int
    tables: Mapping[str, str]  # file name -> SHA-256


class CurationRegisterSource(Protocol):
    """Loads the curation query register and the extract manifest written by ``pgm curate``."""

    def queries(self) -> Sequence[Query]:
        """Every query raised to a data owner."""
        ...

    def extracts(self) -> Sequence[ExtractRecord]:
        """The frozen extract versions with the SHA-256 of each file."""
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

    def key_values(
        self, path: Path, layer: str, fields: tuple[str, ...]
    ) -> list[tuple[object, ...]]:
        """The key tuple of every feature whose key fields are all filled."""
        ...


@dataclass(frozen=True)
class GridSpec:
    """A north-up raster grid in a projected CRS (row 0 is the northern row)."""

    west: float
    north: float
    cell: float
    nx: int
    ny: int
    epsg: int

    def centres(self) -> tuple[Array, Array]:
        """Cell-centre ``(easting, northing)`` arrays of shape ``(ny, nx)``."""
        xs = self.west + (np.arange(self.nx) + 0.5) * self.cell
        ys = self.north - (np.arange(self.ny) + 0.5) * self.cell
        gx, gy = np.meshgrid(xs, ys)
        return gx, gy


@dataclass(frozen=True)
class GeochemPoints:
    """Surface samples of one medium in UTM with their element concentrations."""

    medium: str
    easting: Array
    northing: Array
    values: dict[str, Array]


@dataclass(frozen=True)
class EvidenceInputs:
    """Everything the targeting model reads, in the project UTM CRS.

    ``intrusive_*`` are plan positions of drill intercepts logged as intrusion (interpreted from
    drilling only); ``structure`` is a mapped structural trend (point and UTM azimuth).
    """

    grid: GridSpec
    tmi_nt: Array
    analytic_signal_nt_m: Array
    geochem: tuple[GeochemPoints, ...]
    intrusive_easting: Array
    intrusive_northing: Array
    structure: tuple[float, float, float]


class EvidenceSource(Protocol):
    """Supplies the evidence data (grids, samples, drill intercepts)."""

    def load(self) -> EvidenceInputs:
        """Read and georeference everything in UTM."""
        ...


class PointGridder(Protocol):
    """Interpolates scattered values to a grid (NaN outside the data hull)."""

    def grid(self, spec: GridSpec, easting: Array, northing: Array, values: Array) -> Array:
        """Return an array of shape ``(ny, nx)``."""
        ...


class TruthFootprintSource(Protocol):
    """The true mineralised footprint on the grid, used only to validate the model."""

    def footprint(self, spec: GridSpec) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
        """Return ``(is_footprint, is_covered)``; cells outside the truth extent are not covered."""
        ...


class TargetWriter(Protocol):
    """Persists the targeting products (rasters, target polygons, table, report)."""

    def write(self, result: "TargetingResult") -> None:
        """Write GeoTIFFs, the ``target_drill_pl`` layer, the table and the report."""
        ...


class GeodesicArea(Protocol):
    """Area and perimeter of a polygon given in WGS 84 longitude and latitude."""

    def area_m2(self, lon: Array, lat: Array) -> float:
        """Geodesic area in square metres on the WGS 84 ellipsoid."""
        ...

    def perimeter_m(self, lon: Array, lat: Array) -> float:
        """Geodesic perimeter in metres."""
        ...
