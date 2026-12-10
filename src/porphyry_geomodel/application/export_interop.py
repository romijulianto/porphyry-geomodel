"""Use cases: export to exchange formats with a read-back check; import a surface into 2D."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.geomodel_ports import (
    FootprintStore,
    InteropExporter,
    SurfaceImporter,
)
from porphyry_geomodel.domain.interchange import InteropBundle, SurfaceFootprint
from porphyry_geomodel.domain.mesh import SurfaceMesh

TOLERANCE_M = 1e-6


def geometry_error(original: InteropBundle, back: InteropBundle) -> tuple[float, list[str]]:
    """Largest coordinate difference (m) between a bundle and its read-back, with what was compared.

    Compared where both sides have it: collar coordinates, trace vertices (matched by hole id),
    surface triangle corners (same order) and block centroids. A count mismatch returns infinity.
    """
    worst, compared = 0.0, []
    if original.database.collars and back.database.collars:
        worst = max(worst, _diff_dict(_collar_xyz(original), _collar_xyz(back)))
        compared.append("collars")
    if original.traces and back.traces:
        worst = max(worst, _diff_dict(_trace_xyz(original), _trace_xyz(back)))
        compared.append("traces")
    if original.surfaces and back.surfaces:
        by_name = {s.name: s for s in back.surfaces}
        for s in original.surfaces:
            other = by_name.get(s.name) or by_name.get(s.name.replace(" ", "_"))
            if other is None or other.n_faces != s.n_faces:
                return float("inf"), compared
            worst = max(
                worst, float(np.abs(s.vertices[s.faces] - other.vertices[other.faces]).max())
            )
        compared.append("surfaces")
    if original.blocks is not None and back.blocks is not None:
        a_blocks, b_blocks = original.blocks, back.blocks
        ca = a_blocks.definition.centroids()[a_blocks.in_ground]
        cb = b_blocks.definition.centroids()[b_blocks.in_ground]
        if ca.shape != cb.shape:
            return float("inf"), compared
        same_codes = np.array_equal(
            a_blocks.lithology[a_blocks.in_ground], b_blocks.lithology[b_blocks.in_ground]
        ) and np.array_equal(
            a_blocks.weathering[a_blocks.in_ground], b_blocks.weathering[b_blocks.in_ground]
        )
        worst = max(worst, float(np.abs(ca - cb).max()) if same_codes else float("inf"))
        compared.append("block model")
    return worst, compared


def _collar_xyz(bundle: InteropBundle) -> dict[str, NDArray[np.float64]]:
    return {c.hole_id: np.array([c.x, c.y, c.z], dtype=float) for c in bundle.database.collars}


def _trace_xyz(bundle: InteropBundle) -> dict[str, NDArray[np.float64]]:
    return {t.hole_id: t.xyz for t in bundle.traces}


def _diff_dict(a: dict[str, NDArray[np.float64]], b: dict[str, NDArray[np.float64]]) -> float:
    if set(a) != set(b) or any(a[k].shape != b[k].shape for k in a):
        return float("inf")
    return max((float(np.abs(a[k] - b[k]).max()) for k in a), default=0.0)


@dataclass(frozen=True)
class FormatResult:
    """What one exporter wrote and how well it read back."""

    format_name: str
    files: tuple[Path, ...]
    max_error_m: float
    compared: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """True when the round trip is within the AC20 tolerance."""
        return self.max_error_m <= TOLERANCE_M


class InteropReportWriter(Protocol):
    """Persists the round-trip results."""

    def write(self, results: Sequence[FormatResult]) -> None:
        """Write the report."""
        ...


class ExportInterop:
    """Write the bundle in every format and read each one back (AC20)."""

    def __init__(
        self,
        exporters: Sequence[InteropExporter],
        directory: Path,
        report: InteropReportWriter | None = None,
    ) -> None:
        """Wire the exporters, the output directory and an optional report writer."""
        self._exporters = list(exporters)
        self._dir = directory
        self._report = report

    def execute(self, bundle: InteropBundle) -> list[FormatResult]:
        """Export and verify every format; failures of one format do not stop the others."""
        results: list[FormatResult] = []
        for exporter in self._exporters:
            folder = self._dir / exporter.format_name
            files = exporter.export(bundle, folder)
            if not files:
                continue
            back = exporter.read_back(folder)
            error, compared = geometry_error(bundle, back)
            results.append(FormatResult(exporter.format_name, tuple(files), error, tuple(compared)))
        if self._report:
            self._report.write(results)
        return results


class FootprintBuilder(Protocol):
    """Derives a plan footprint and elevation contours from a surface."""

    def build(self, mesh: SurfaceMesh, contour_interval_m: float) -> SurfaceFootprint:
        """Footprint polygon(s) and contour lines in mine-grid coordinates."""
        ...


class ImportSurface:
    """Read a surface from an exchange file and derive its GIS products (UC-5 import back)."""

    def __init__(
        self,
        importer: SurfaceImporter,
        builder: FootprintBuilder,
        store: FootprintStore,
        contour_interval_m: float = 20.0,
    ) -> None:
        """Wire the importer, the footprint builder and the store."""
        self._importer = importer
        self._builder = builder
        self._store = store
        self._interval = contour_interval_m

    def execute(self, path: Path) -> tuple[SurfaceFootprint, Path]:
        """Import ``path`` and write footprint and contours."""
        mesh = self._importer.read_surface(path)
        footprint = self._builder.build(mesh, self._interval)
        return footprint, self._store.save(footprint)
