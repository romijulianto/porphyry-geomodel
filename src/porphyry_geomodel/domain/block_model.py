"""Regular block model definition (axis-aligned, in the local mine grid)."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class BlockModelDefinition:
    """Origin (lower-left-bottom corner), block size and block counts of a regular grid."""

    x0: float
    y0: float
    z0: float
    dx: float
    dy: float
    dz: float
    nx: int
    ny: int
    nz: int

    def __post_init__(self) -> None:
        """Reject non-positive sizes or counts."""
        if min(self.dx, self.dy, self.dz) <= 0 or min(self.nx, self.ny, self.nz) <= 0:
            raise ValueError("block sizes and counts must be positive")

    @property
    def n_blocks(self) -> int:
        """Total number of blocks."""
        return self.nx * self.ny * self.nz

    @property
    def block_volume(self) -> float:
        """Volume of one block in cubic metres."""
        return self.dx * self.dy * self.dz

    def extent(self) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
        """Model bounds as ``((xmin, xmax), (ymin, ymax), (zmin, zmax))``."""
        return (
            (self.x0, self.x0 + self.nx * self.dx),
            (self.y0, self.y0 + self.ny * self.dy),
            (self.z0, self.z0 + self.nz * self.dz),
        )

    def centroids(self) -> NDArray[np.float64]:
        """Block centres as an ``(n_blocks, 3)`` array; index = ``ix + nx * (iy + ny * iz)``."""
        xs = self.x0 + (np.arange(self.nx) + 0.5) * self.dx
        ys = self.y0 + (np.arange(self.ny) + 0.5) * self.dy
        zs = self.z0 + (np.arange(self.nz) + 0.5) * self.dz
        gz, gy, gx = np.meshgrid(zs, ys, xs, indexing="ij")
        return np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    def indices_of(self, points: NDArray[np.float64]) -> NDArray[np.int64]:
        """Linear index of the block containing each point, ``-1`` outside the grid."""
        p = np.asarray(points, dtype=float).reshape(-1, 3)
        ix = np.floor((p[:, 0] - self.x0) / self.dx).astype(np.int64)
        iy = np.floor((p[:, 1] - self.y0) / self.dy).astype(np.int64)
        iz = np.floor((p[:, 2] - self.z0) / self.dz).astype(np.int64)
        inside = (
            (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny) & (iz >= 0) & (iz < self.nz)
        )
        return np.where(inside, ix + self.nx * (iy + self.ny * iz), -1)

    def index_of(self, x: float, y: float, z: float) -> int | None:
        """Linear index of the block containing a point, or ``None`` if outside."""
        ix = int(np.floor((x - self.x0) / self.dx))
        iy = int(np.floor((y - self.y0) / self.dy))
        iz = int(np.floor((z - self.z0) / self.dz))
        if not (0 <= ix < self.nx and 0 <= iy < self.ny and 0 <= iz < self.nz):
            return None
        return ix + self.nx * (iy + self.ny * iz)
