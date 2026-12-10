"""Ports of the geological modelling, block model, rendering and exchange use cases."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import InteropBundle, SurfaceFootprint
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.structural import StructuralInputs


class GeologicalModel(Protocol):
    """A fitted 3D geological model that can be queried anywhere in the mine grid."""

    def lithology_at(self, xyz: NDArray[np.float64]) -> NDArray[np.int8]:
        """Lithology codes (``LITHOLOGY_CODES`` indices); ``AIR`` above topography."""
        ...

    def weathering_at(self, xyz: NDArray[np.float64]) -> NDArray[np.int8]:
        """Weathering codes (``WEATHERING_CODES`` indices); ``AIR`` above topography."""
        ...

    def topography_at(self, xy: NDArray[np.float64]) -> NDArray[np.float64]:
        """Topographic elevation (RL) at plan positions."""
        ...

    def lithology_on_grid(self, definition: BlockModelDefinition) -> NDArray[np.int8]:
        """Lithology at every block centroid of a regular grid (fast path for block models)."""
        ...


class TrueGeologySource(Protocol):
    """The true lithology and weathering along the holes (synthetic data only).

    A real project has no such source; the synthetic generator writes one so that the agreement of
    the model with the logs can be restated against the true geology.
    """

    def codes_at(self, hole_id: str, depths: Sequence[float]) -> tuple[list[str], list[str]] | None:
        """True lithology and weathering codes at depths (``None`` if the hole is unknown)."""
        ...


class StructuralModeller(Protocol):
    """Builds a geological model from contact points and orientations."""

    def build(self, inputs: StructuralInputs) -> GeologicalModel:
        """Fit the model."""
        ...


class SurfaceExtractor(Protocol):
    """Extracts triangulated surfaces (unit contacts, weathering bases, topography)."""

    def extract(
        self, model: GeologicalModel, definition: BlockModelDefinition, structural: StructuralInputs
    ) -> tuple[SurfaceMesh, ...]:
        """Return the model surfaces as meshes in the mine grid."""
        ...


class ModelAuditor(Protocol):
    """Optional accuracy measurement against a reference (the synthetic true geometry)."""

    def audit(self, model: GeologicalModel, inputs: StructuralInputs) -> dict[str, float]:
        """Return named accuracy figures (for the report only; never used to build the model)."""
        ...


class ModelReportStore(Protocol):
    """Persists the model validation report and the structural input data."""

    def save(self, report: object, inputs: StructuralInputs) -> None:
        """Write the report and the contact data."""
        ...


class BlockModelStore(Protocol):
    """Persists a block model and its surfaces."""

    def save(self, model: BlockModel, surfaces: Sequence[SurfaceMesh]) -> list[Path]:
        """Write the block model table and the surface meshes; return the files."""
        ...


class Renderer(Protocol):
    """Draws static figures and the interactive viewer from a bundle."""

    def render(self, bundle: InteropBundle) -> list[Path]:
        """Write the figures and the viewer; return the files written."""
        ...


class InteropExporter(Protocol):
    """Writes a bundle in one exchange format and reads it back."""

    format_name: str

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write the files of this format."""
        ...

    def read_back(self, directory: Path) -> InteropBundle:
        """Read the files written by ``export`` (geometry only where the format has no tables)."""
        ...


class SurfaceImporter(Protocol):
    """Reads a triangulated surface from an exchange file."""

    def read_surface(self, path: Path) -> SurfaceMesh:
        """Read one surface."""
        ...


class FootprintStore(Protocol):
    """Writes the 2D products of an imported surface."""

    def save(self, footprint: SurfaceFootprint) -> Path:
        """Write GeoJSON-like features in mine-grid coordinates; return the file."""
        ...
