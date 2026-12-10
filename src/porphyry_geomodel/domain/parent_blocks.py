"""Parent cells: whole groups of sub-blocks that are estimated together (ADR-0009).

The block model keeps its sub-blocks (the geology and the volume at contacts are resolved at
sub-block size); grades are estimated once per parent cell and domain, at parent support, and
every sub-block of that domain inside the parent inherits the estimate.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.block_model import BlockModelDefinition

Array = NDArray[np.float64]


@dataclass(frozen=True)
class ParentGrid:
    """A grid of parent cells, each ``factor`` sub-blocks wide, over a sub-block definition."""

    definition: BlockModelDefinition
    factor: tuple[int, int, int]

    @classmethod
    def of_size(
        cls, definition: BlockModelDefinition, size: tuple[float, float, float]
    ) -> "ParentGrid":
        """Parent grid of cell ``size`` (each a whole multiple of the sub-block size)."""
        sub = (definition.dx, definition.dy, definition.dz)
        factor = []
        for s, d in zip(size, sub, strict=True):
            f = round(s / d)
            if f < 1 or abs(f * d - s) > 1e-6 * d:
                raise ValueError(f"parent size {size} is not a multiple of the sub-block {sub}")
            factor.append(int(f))
        return cls(definition, (factor[0], factor[1], factor[2]))

    @property
    def size(self) -> tuple[float, float, float]:
        """Parent cell size in metres."""
        d = self.definition
        return (d.dx * self.factor[0], d.dy * self.factor[1], d.dz * self.factor[2])

    @property
    def shape(self) -> tuple[int, int, int]:
        """Parent cells along x, y and z (the last row may be partly outside the model)."""
        d = self.definition
        fx, fy, fz = self.factor
        return (-(-d.nx // fx), -(-d.ny // fy), -(-d.nz // fz))

    @property
    def n_parents(self) -> int:
        """Number of parent cells."""
        nx, ny, nz = self.shape
        return nx * ny * nz

    def parent_index(self) -> NDArray[np.int64]:
        """Linear parent index of every sub-block (sub-block order of the definition)."""
        d = self.definition
        nx, ny, _ = self.shape
        iz, iy, ix = np.meshgrid(
            np.arange(d.nz) // self.factor[2],
            np.arange(d.ny) // self.factor[1],
            np.arange(d.nx) // self.factor[0],
            indexing="ij",
        )
        return (ix + nx * (iy + ny * iz)).ravel().astype(np.int64)

    def centroids(self) -> Array:
        """Parent cell centres, index ``ix + nx * (iy + ny * iz)``."""
        d = self.definition
        sx, sy, sz = self.size
        nx, ny, nz = self.shape
        xs = d.x0 + (np.arange(nx) + 0.5) * sx
        ys = d.y0 + (np.arange(ny) + 0.5) * sy
        zs = d.z0 + (np.arange(nz) + 0.5) * sz
        gz, gy, gx = np.meshgrid(zs, ys, xs, indexing="ij")
        return np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])
