"""Use case: the DTM as a decimated TIN and an ASCII grid in the mine grid, read back (AC89)."""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from porphyry_geomodel.domain.constraint_layers import Terrain
from porphyry_geomodel.domain.dtm import Decimation, decimate, sample_grid
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.topography import TopographyGrid

ASCII_GRID_DECIMALS = 3  # millimetres


class TinExporter(Protocol):
    """One TIN format (GOCAD TSurf, DXF 3DFACE, OMF surface)."""

    format_name: str

    def export(self, mesh: SurfaceMesh, directory: Path) -> list[Path]:
        """Write the surface."""
        ...

    def read_back(self, directory: Path) -> SurfaceMesh:
        """Read it back."""
        ...


class GridExporter(Protocol):
    """A regular-grid format (ESRI ASCII grid with a JSON sidecar)."""

    format_name: str

    def export(
        self, grid: TopographyGrid, directory: Path, sidecar: dict[str, object]
    ) -> list[Path]:
        """Write the grid and its sidecar."""
        ...

    def read_back(self, directory: Path) -> TopographyGrid:
        """Read the grid back with an independent reader."""
        ...


@dataclass(frozen=True)
class DtmResult:
    """One format of the DTM: its files and the largest read-back difference."""

    format_name: str
    kind: str  # "tin" or "grid"
    files: tuple[Path, ...]
    max_error_m: float  # TIN: corner coordinates; grid: levels at the nodes
    reader: str


@dataclass(frozen=True)
class DtmExport:
    """Everything the DTM export produced."""

    grid: TopographyGrid
    mesh: SurfaceMesh
    decimation: Decimation
    results: tuple[DtmResult, ...]


class ExportDtm:
    """Sample the DTM, decimate it, write every format and read each one back."""

    def __init__(
        self,
        terrain: Terrain,
        spacing_m: float,
        tin_spacing_m: float,
        tin_exporters: Sequence[TinExporter],
        grid_exporter: GridExporter,
        directory: Path,
        mine_grid_ref: dict[str, object],
        readers: dict[str, str],
        terrain_description: str,
    ) -> None:
        """``tin_spacing_m`` must be a whole multiple of ``spacing_m``."""
        stride = round(tin_spacing_m / spacing_m)
        if stride < 1 or abs(stride * spacing_m - tin_spacing_m) > 1e-9:
            raise ValueError("tin_spacing_m must be a whole multiple of dtm_spacing_m")
        self._terrain, self._spacing, self._stride = terrain, spacing_m, stride
        self._tin, self._grid_exporter, self._dir = list(tin_exporters), grid_exporter, directory
        self._ref, self._readers, self._description = mine_grid_ref, readers, terrain_description

    def execute(self, extent: tuple[float, float, float, float]) -> DtmExport:
        """``extent``: (x_min, y_min, x_max, y_max) in the mine grid; the grid only grows."""
        grid = sample_grid(self._terrain, *extent, self._spacing, self._stride)
        mesh, stats = decimate(grid, self._stride, name="dtm")
        results: list[DtmResult] = []
        for exporter in self._tin:
            folder = self._dir / exporter.format_name
            files = exporter.export(mesh, folder)
            back = exporter.read_back(folder)
            results.append(
                DtmResult(
                    exporter.format_name,
                    "tin",
                    tuple(files),
                    _tin_error(mesh, back),
                    self._readers.get(exporter.format_name, "this repository's own reader"),
                )
            )
        folder = self._dir / self._grid_exporter.format_name
        sidecar = self._sidecar(grid, stats)
        files = self._grid_exporter.export(grid, folder, sidecar)
        back_grid = self._grid_exporter.read_back(folder)
        error = (
            float(np.abs(back_grid.rl - grid.rl).max())
            if back_grid.rl.shape == grid.rl.shape
            else float("inf")
        )
        results.append(
            DtmResult(
                self._grid_exporter.format_name,
                "grid",
                tuple(files),
                error,
                self._readers.get(self._grid_exporter.format_name, "this repository's reader"),
            )
        )
        self._dir.mkdir(parents=True, exist_ok=True)
        (self._dir / "dtm.json").write_text(
            json.dumps(self._summary(grid, stats, results), indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return DtmExport(grid, mesh, stats, tuple(results))

    def _grid_description(self, grid: TopographyGrid) -> dict[str, object]:
        return {
            "axes": "mine-grid X (east) and Y (north); the grid is axis-aligned in the mine grid, "
            "not in UTM",
            "value": "RL in metres (elevation + rl_offset), rounded to "
            f"10^-{ASCII_GRID_DECIMALS} m",
            "registration": "values are at the cell centres, which are the grid nodes",
            "node_origin_xy": [grid.x0, grid.y0],
            "spacing_m": grid.spacing_m,
            "columns": grid.nx,
            "rows": grid.ny,
        }

    def _sidecar(self, grid: TopographyGrid, stats: Decimation) -> dict[str, object]:
        return {
            "description": "DTM in the local mine grid; synthetic, fictional",
            "mine_grid_definition": {
                **self._ref,
                "file": "../" + str(self._ref["file"]),  # one folder deeper than dtm.json
            },
            "terrain": self._description,
            "grid": self._grid_description(grid),
            "projection_file": "none written: the mine grid is an engineering CRS with no EPSG "
            "code and no ESRI .prj form; use mine_grid.wkt from the definition",
            "tin_decimation": asdict(stats),
        }

    def _summary(
        self, grid: TopographyGrid, stats: Decimation, results: Sequence[DtmResult]
    ) -> dict[str, object]:
        return {
            "description": "DTM in the local mine grid; synthetic, fictional",
            "mine_grid_definition": self._ref,
            "terrain": self._description,
            "grid": self._grid_description(grid),
            "tin_decimation": {
                **asdict(stats),
                "statement": (
                    f"The TIN keeps every {stats.stride}-th node of the "
                    f"{stats.source_spacing_m:g} m grid ({stats.tin_spacing_m:g} m spacing): "
                    f"{stats.n_tin_vertices} of "
                    f"{stats.n_source_nodes} nodes, {stats.n_triangles} triangles. Against the "
                    f"source grid nodes it differs by at most {stats.max_abs_dz_m:.2f} m "
                    f"(RMS {stats.rms_dz_m:.2f} m)."
                ),
            },
            "formats": [
                {
                    "format": r.format_name,
                    "kind": r.kind,
                    "files": [p.name for p in r.files],
                    "read_back_by": r.reader,
                    "max_read_back_error_m": r.max_error_m,
                }
                for r in results
            ],
        }


def _tin_error(source: SurfaceMesh, back: SurfaceMesh) -> float:
    """Largest corner difference over the faces, infinity if the face count differs."""
    if back.n_faces != source.n_faces:
        return float("inf")
    return float(np.abs(source.vertices[source.faces] - back.vertices[back.faces]).max())
