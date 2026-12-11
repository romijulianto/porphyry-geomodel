"""The DTM as a regular grid and a decimated TIN in the mine grid (spec 005 B, AC89).

The terrain is sampled on a regular grid (nodes at ``x0 + i d``, ``y0 + j d``; RL in metres, the
grid axes are the mine-grid X and Y). The TIN keeps every ``stride``-th node in both directions
and splits each coarse cell into two triangles; the diagonal of each cell is the one that fits the
source nodes of that cell better. The decimation is therefore stated, not hidden: the report gives
the node counts, the triangle count and the largest and RMS vertical difference between the TIN
and the source grid at every source node.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.mesh import SurfaceMesh

Array = NDArray[np.float64]


@dataclass(frozen=True)
class DtmGrid:
    """Terrain levels (RL, metres) at the nodes of a regular grid; ``rl`` has shape (ny, nx)."""

    x0: float
    y0: float
    spacing_m: float
    rl: Array

    @property
    def ny(self) -> int:
        """Rows (northing direction)."""
        return int(self.rl.shape[0])

    @property
    def nx(self) -> int:
        """Columns (easting direction)."""
        return int(self.rl.shape[1])

    def node_xy(self) -> tuple[Array, Array]:
        """Mine-grid X and Y of every node, shape (ny, nx)."""
        xs = self.x0 + self.spacing_m * np.arange(self.nx)
        ys = self.y0 + self.spacing_m * np.arange(self.ny)
        return np.meshgrid(xs, ys)


@dataclass(frozen=True)
class Decimation:
    """What the TIN kept of the grid and how far it is from it."""

    source_spacing_m: float
    tin_spacing_m: float
    stride: int
    n_source_nodes: int
    n_tin_vertices: int
    n_triangles: int
    max_abs_dz_m: float
    rms_dz_m: float


def sample_grid(
    terrain: Callable[[Array, Array], Array],
    x_min: float,
    y_min: float,
    x_max: float,
    y_max: float,
    spacing_m: float,
    stride: int,
) -> DtmGrid:
    """Grid covering the extent, with a size that the TIN stride divides exactly.

    The origin is rounded down to the coarse spacing so that the TIN nodes fall on round
    coordinates; the extent only grows.
    """
    coarse = spacing_m * stride
    x0 = float(np.floor(x_min / coarse) * coarse)
    y0 = float(np.floor(y_min / coarse) * coarse)
    cells_x = int(np.ceil((x_max - x0) / coarse))
    cells_y = int(np.ceil((y_max - y0) / coarse))
    nx, ny = cells_x * stride + 1, cells_y * stride + 1
    grid = DtmGrid(x0, y0, spacing_m, np.zeros((ny, nx)))
    x, y = grid.node_xy()
    return DtmGrid(x0, y0, spacing_m, np.asarray(terrain(x, y), dtype=float))


def _cell_heights(rl: Array, stride: int) -> tuple[Array, Array, Array, Array]:
    """Corner heights z00, z10, z01, z11 of every coarse cell, each (cy, cx)."""
    z00 = rl[:-1:stride, :-1:stride]
    z10 = rl[:-1:stride, stride::stride]
    z01 = rl[stride::stride, :-1:stride]
    z11 = rl[stride::stride, stride::stride]
    return z00, z10, z01, z11


def _both_interpolants(grid: DtmGrid, stride: int) -> tuple[Array, Array]:
    """TIN height at every source node for the two diagonals; shape (ny - 1 + ..., ...) per node.

    Returned arrays have the shape of the source grid. Nodes on a shared cell edge take the value
    of the cell to their lower-left (the edge height is the same in both cells).
    """
    ny, nx = grid.rl.shape
    z00, z10, z01, z11 = _cell_heights(grid.rl, stride)
    j, i = np.mgrid[0:ny, 0:nx]
    cj = np.minimum(j // stride, z00.shape[0] - 1)
    ci = np.minimum(i // stride, z00.shape[1] - 1)
    u = (i - ci * stride) / stride
    v = (j - cj * stride) / stride
    a, b, c, d = z00[cj, ci], z10[cj, ci], z01[cj, ci], z11[cj, ci]
    # diagonal "/" from (0,0) to (1,1): triangles v <= u and v > u
    slash = np.where(v <= u, a + u * (b - a) + v * (d - b), a + u * (d - c) + v * (c - a))
    # diagonal "\" from (1,0) to (0,1): triangles u + v <= 1 and u + v > 1
    back = np.where(
        u + v <= 1.0, a + u * (b - a) + v * (c - a), d + (1 - u) * (c - d) + (1 - v) * (b - d)
    )
    return slash.astype(float), back.astype(float)


def decimate(grid: DtmGrid, stride: int, name: str = "dtm") -> tuple[SurfaceMesh, Decimation]:
    """Decimated TIN of the grid and the statement of what the decimation did."""
    if stride < 1 or (grid.nx - 1) % stride or (grid.ny - 1) % stride:
        raise ValueError("the grid size minus one must be a multiple of the TIN stride")
    slash, back = _both_interpolants(grid, stride)
    ny, nx = grid.rl.shape
    z00, _, _, _ = _cell_heights(grid.rl, stride)
    cy, cx = z00.shape
    j, i = np.mgrid[0:ny, 0:nx]
    cell = np.minimum(j // stride, cy - 1) * cx + np.minimum(i // stride, cx - 1)
    err_slash = np.bincount(cell.ravel(), ((slash - grid.rl) ** 2).ravel(), minlength=cy * cx)
    err_back = np.bincount(cell.ravel(), ((back - grid.rl) ** 2).ravel(), minlength=cy * cx)
    use_back = (err_back < err_slash).reshape(cy, cx)
    node_back = use_back[np.minimum(j // stride, cy - 1), np.minimum(i // stride, cx - 1)]
    tin_rl = np.where(node_back, back, slash)
    dz = tin_rl - grid.rl
    # vertices: the coarse nodes, row-major
    cols = np.arange(0, nx, stride)
    rows = np.arange(0, ny, stride)
    xs = grid.x0 + grid.spacing_m * cols
    ys = grid.y0 + grid.spacing_m * rows
    gx, gy = np.meshgrid(xs, ys)
    vertices = np.column_stack([gx.ravel(), gy.ravel(), grid.rl[np.ix_(rows, cols)].ravel()])
    n_cols = len(cols)
    faces = []
    for r in range(cy):
        for k in range(cx):
            p00, p10 = r * n_cols + k, r * n_cols + k + 1
            p01, p11 = (r + 1) * n_cols + k, (r + 1) * n_cols + k + 1
            if use_back[r, k]:
                faces += [(p00, p10, p01), (p10, p11, p01)]
            else:
                faces += [(p00, p10, p11), (p00, p11, p01)]
    mesh = SurfaceMesh(name, vertices, np.array(faces, dtype=np.int64))
    stats = Decimation(
        source_spacing_m=grid.spacing_m,
        tin_spacing_m=grid.spacing_m * stride,
        stride=stride,
        n_source_nodes=grid.nx * grid.ny,
        n_tin_vertices=mesh.n_vertices,
        n_triangles=mesh.n_faces,
        max_abs_dz_m=float(np.abs(dz).max()),
        rms_dz_m=float(np.sqrt(np.mean(dz**2))),
    )
    return mesh, stats
