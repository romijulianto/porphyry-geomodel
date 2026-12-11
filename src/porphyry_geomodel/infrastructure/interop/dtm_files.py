"""DTM files: TIN through the existing writers, and an ESRI ASCII grid with a JSON sidecar (AC89).

The TIN formats reuse the TSurf, DXF (3DFACE) and OMF exporters with a bundle that holds only the
surface. The ASCII grid has the six header lines of the ESRI ASCII format
(``ncols nrows xllcorner yllcorner cellsize NODATA_value``), rows from north to south. The values
are RL in metres, at the grid nodes; the corner is shifted half a cell so that the cell centres are
the nodes. The grid is axis-aligned in the **mine grid**, so no georeferencing in a national CRS
is implied: ``<name>.asc.json`` carries the mine-grid definition reference. GDAL, through
``rasterio``, reads it back (an independent reader).
"""

import json
from pathlib import Path

import rasterio

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.topography import TopographyGrid
from porphyry_geomodel.infrastructure.interop.common import DECIMALS, bundle_of, safe_name
from porphyry_geomodel.infrastructure.interop.dxf import DxfExporter
from porphyry_geomodel.infrastructure.interop.omf_format import OmfExporter
from porphyry_geomodel.infrastructure.interop.tsurf import TSurfExporter

NODATA = -9999
GRID_DECIMALS = 3
PROJECT = "bukit-hijau-dtm"


class _BundleTin:
    """A TIN exporter built on an existing bundle exporter (surface only)."""

    def __init__(self, inner: DxfExporter | OmfExporter | TSurfExporter) -> None:
        self._inner = inner
        self.format_name = inner.format_name

    def export(self, mesh: SurfaceMesh, directory: Path) -> list[Path]:
        """Write the mesh as the only surface of a bundle."""
        bundle: InteropBundle = bundle_of(surfaces=[mesh], project=PROJECT)
        return self._inner.export(bundle, directory)

    def read_back(self, directory: Path) -> SurfaceMesh:
        """Read the first surface back."""
        return self._inner.read_back(directory).surfaces[0]


def tin_exporters() -> list[_BundleTin]:
    """TSurf, DXF 3DFACE and OMF surface, each for the DTM alone."""
    return [_BundleTin(TSurfExporter()), _BundleTin(DxfExporter()), _BundleTin(OmfExporter())]


class AsciiGridExporter:
    """ESRI ASCII grid of the DTM with a JSON sidecar; read back through GDAL."""

    format_name = "ascii-grid"

    def export(
        self, grid: TopographyGrid, directory: Path, sidecar: dict[str, object]
    ) -> list[Path]:
        """Write ``dtm.asc`` and ``dtm.asc.json``."""
        directory.mkdir(parents=True, exist_ok=True)
        half = grid.spacing_m / 2.0
        header = [
            f"ncols {grid.nx}",
            f"nrows {grid.ny}",
            f"xllcorner {grid.x0 - half:.{DECIMALS}f}",
            f"yllcorner {grid.y0 - half:.{DECIMALS}f}",
            f"cellsize {grid.spacing_m:.{DECIMALS}f}",
            f"NODATA_value {NODATA}",
        ]
        rows = [" ".join(f"{v:.{GRID_DECIMALS}f}" for v in row) for row in grid.rl[::-1]]
        path = directory / f"{safe_name('dtm')}.asc"
        path.write_text("\n".join([*header, *rows]) + "\n", encoding="utf-8", newline="\n")
        meta = directory / "dtm.asc.json"
        meta.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8", newline="\n")
        return [path, meta]

    def read_back(self, directory: Path) -> TopographyGrid:
        """Read the grid with GDAL (rasterio); node coordinates come from the raster geometry."""
        with rasterio.open(directory / "dtm.asc") as src:
            data = src.read(1).astype(float)[::-1]
            cell = float(src.transform.a)
            x0 = float(src.transform.c) + cell / 2.0
            y0 = float(src.bounds.bottom) + cell / 2.0
        return TopographyGrid(x0, y0, cell, cell, data)
