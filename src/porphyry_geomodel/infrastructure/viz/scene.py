"""Scene building shared by the static figures and the web viewer (PyVista geometry)."""

import numpy as np
import pyvista as pv
from numpy.typing import NDArray

from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, WEATHERING_CODES

#: Categorical colours (hex) of the lithology and weathering codes.
LITHOLOGY_COLOURS = {"AND": "#8fa89a", "VCL": "#d9c38f", "POR": "#c0392b", "DYK": "#1f3a93"}
WEATHERING_COLOURS = {"LCH": "#e67e22", "OXD": "#f4d03f", "SUP": "#16a085", "HYP": "#7f8c8d"}
LITHOLOGY_NAMES = {
    "AND": "Andesite",
    "VCL": "Volcaniclastic",
    "POR": "Diorite porphyry stock",
    "DYK": "Late barren dyke",
}
WEATHERING_NAMES = {
    "LCH": "Leached cap",
    "OXD": "Oxide",
    "SUP": "Supergene",
    "HYP": "Hypogene (fresh)",
}


def rgb(hex_colour: str) -> NDArray[np.uint8]:
    """``#rrggbb`` as an RGB triple."""
    return np.array([int(hex_colour[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.uint8)


def polydata(mesh: SurfaceMesh) -> pv.PolyData:
    """PyVista triangle mesh of a ``SurfaceMesh``."""
    faces = np.c_[np.full(mesh.n_faces, 3), mesh.faces].ravel()
    return pv.PolyData(mesh.vertices.copy(), faces)


def cu_along(bundle: InteropBundle, trace: HoleTrace) -> NDArray[np.float64]:
    """Cu % at each trace vertex, taken from the assay interval containing its depth (NaN if none)."""
    rows = [
        (a.from_m, a.to_m, a.cu_pct)
        for a in bundle.database.assays
        if a.hole_id == trace.hole_id and a.cu_pct is not None
    ]
    cu = np.full(len(trace.depths), np.nan)
    for lo, hi, value in rows:
        cu[(trace.depths >= lo) & (trace.depths <= hi)] = value
    return cu


def traces_polydata(bundle: InteropBundle) -> pv.PolyData:
    """All hole traces as one polyline mesh with a ``Cu_pct`` point array."""
    points, lines, cu = [], [], []
    offset = 0
    for t in bundle.traces:
        n = len(t.depths)
        points.append(t.xyz)
        lines.append(np.r_[n, np.arange(offset, offset + n)])
        cu.append(cu_along(bundle, t))
        offset += n
    mesh = pv.PolyData()
    mesh.points = np.vstack(points)
    mesh.lines = np.concatenate(lines)
    mesh.point_data["Cu_pct"] = np.concatenate(cu)
    return mesh


def block_grid(blocks: BlockModel) -> pv.ImageData:
    """The block model as an ``ImageData`` with cell arrays ``lith``, ``weath`` and colours."""
    d = blocks.definition
    grid = pv.ImageData(
        dimensions=(d.nx + 1, d.ny + 1, d.nz + 1),
        spacing=(d.dx, d.dy, d.dz),
        origin=(d.x0, d.y0, d.z0),
    )
    grid.cell_data["lith"] = blocks.lithology.astype(np.int16)
    grid.cell_data["weath"] = blocks.weathering.astype(np.int16)
    return grid


def colour_cells(
    grid: pv.DataSet, field: str, colours: dict[str, str], codes: tuple[str, ...]
) -> None:
    """Add an ``rgb`` cell array that colours the cells by categorical code."""
    values = np.asarray(grid.cell_data[field])
    out = np.full((len(values), 3), 255, dtype=np.uint8)
    for i, code in enumerate(codes):
        out[values == i] = rgb(colours[code])
    grid.cell_data["rgb"] = out


def in_ground(grid: pv.ImageData) -> pv.UnstructuredGrid:
    """Cells below topography only."""
    return grid.threshold(AIR + 0.5, scalars="lith")


def legend(colours: dict[str, str], names: dict[str, str]) -> list[list[str]]:
    """Legend entries ``[label, colour]`` for ``add_legend``."""
    return [[f"{k} {names[k]}", colours[k]] for k in colours]


__all__ = [
    "LITHOLOGY_CODES",
    "LITHOLOGY_COLOURS",
    "LITHOLOGY_NAMES",
    "WEATHERING_CODES",
    "WEATHERING_COLOURS",
    "WEATHERING_NAMES",
    "block_grid",
    "colour_cells",
    "cu_along",
    "in_ground",
    "legend",
    "polydata",
    "rgb",
    "traces_polydata",
]
