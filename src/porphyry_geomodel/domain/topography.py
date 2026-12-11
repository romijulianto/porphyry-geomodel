"""The ground surface of the model as a gridded DTM (spec 005 AC84, ADR-0028).

A terrain model (lidar, photogrammetry, a national DEM) is a raster: heights at the nodes of a
regular grid. The geological model reads its ground surface from such a grid, sampled from the
project DTM over the model extent, and interpolates bilinearly between the nodes. Collar elevations
are not used to draw the ground; they are checked against it.

Coordinates are mine-grid metres and heights are RL, like every other input of the model. The
mine-grid DTM export (``domain/dtm.py``, spec 005 AC89) samples the same class on the same lattice
over a larger extent, so the exported grid is the model's ground where the two overlap.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
#: a terrain model: RL at plan positions (the same signature as ``domain.curation.Terrain``)
Terrain = Callable[[Array, Array], Array]


@dataclass(frozen=True, eq=False)
class TopographyGrid:
    """Heights (RL) at regular grid nodes; ``rl[j, i]`` lies at ``(x0 + i dx, y0 + j dy)``."""

    x0: float
    y0: float
    dx: float
    dy: float
    rl: Array

    @property
    def nx(self) -> int:
        """Nodes along x."""
        return int(self.rl.shape[1])

    @property
    def ny(self) -> int:
        """Nodes along y."""
        return int(self.rl.shape[0])

    @property
    def spacing_m(self) -> float:
        """Node spacing of a square grid (the mine-grid DTM export writes square cells)."""
        if self.dx != self.dy:
            raise ValueError(f"the grid is not square: dx {self.dx:g} m, dy {self.dy:g} m")
        return self.dx

    def node_xy(self) -> tuple[Array, Array]:
        """Mine-grid X and Y of every node, each of shape ``(ny, nx)``."""
        xs = self.x0 + self.dx * np.arange(self.nx)
        ys = self.y0 + self.dy * np.arange(self.ny)
        gx, gy = np.meshgrid(xs, ys)
        return gx, gy

    @property
    def max_rl(self) -> float:
        """Highest node of the surface."""
        return float(self.rl.max())

    @classmethod
    def sample(
        cls, terrain: Terrain, extent: tuple[float, float, float, float], spacing: float
    ) -> "TopographyGrid":
        """Sample ``terrain`` at nodes ``spacing`` apart that cover ``(xmin, xmax, ymin, ymax)``.

        The first node sits on a multiple of the spacing at or before the minimum, the last at or
        beyond the maximum, so the grid never stops short of the extent.
        """
        if not spacing > 0.0:
            raise ValueError("the DTM spacing must be positive")
        xmin, xmax, ymin, ymax = extent
        x0 = math.floor(xmin / spacing) * spacing
        y0 = math.floor(ymin / spacing) * spacing
        nx = math.ceil((xmax - x0) / spacing - 1e-9) + 1
        ny = math.ceil((ymax - y0) / spacing - 1e-9) + 1
        xs = x0 + np.arange(nx) * spacing
        ys = y0 + np.arange(ny) * spacing
        gx, gy = np.meshgrid(xs, ys)
        rl = np.asarray(terrain(gx.ravel(), gy.ravel()), dtype=float).reshape(ny, nx)
        return cls(float(x0), float(y0), float(spacing), float(spacing), rl)

    def __call__(self, xy: Array) -> Array:
        """Bilinear height at plan positions ``(n, 2)``; outside the grid, the nearest edge."""
        fx = np.clip((xy[:, 0] - self.x0) / self.dx, 0.0, self.nx - 1.0)
        fy = np.clip((xy[:, 1] - self.y0) / self.dy, 0.0, self.ny - 1.0)
        i = np.minimum(np.floor(fx).astype(np.int64), max(self.nx - 2, 0))
        j = np.minimum(np.floor(fy).astype(np.int64), max(self.ny - 2, 0))
        tx, ty = fx - i, fy - j
        i1 = np.minimum(i + 1, self.nx - 1)
        j1 = np.minimum(j + 1, self.ny - 1)
        z = self.rl
        return np.asarray(
            (1 - tx) * (1 - ty) * z[j, i]
            + tx * (1 - ty) * z[j, i1]
            + (1 - tx) * ty * z[j1, i]
            + tx * ty * z[j1, i1],
            dtype=float,
        )
