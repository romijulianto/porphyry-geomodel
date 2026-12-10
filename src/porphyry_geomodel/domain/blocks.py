"""Block model: the regular parent-block grid coded with lithology, weathering and domain."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, WEATHERING_CODES

N_WEATHERING = len(WEATHERING_CODES)


def domain_name(lithology: int, weathering: int) -> str:
    """Estimation domain name, e.g. ``POR-SUP`` (the same convention as the composites)."""
    if lithology == AIR or weathering == AIR:
        return "AIR"
    return f"{LITHOLOGY_CODES[lithology]}-{WEATHERING_CODES[weathering]}"


@dataclass(frozen=True)
class BlockModel:
    """Parent blocks of a regular grid with geological codes.

    The grid is axis-aligned in the local mine grid (``rotation_deg`` is 0: the mine grid is
    already the project grid, and the CRS chain to UTM is applied at publication time). Blocks
    above topography carry ``AIR`` and are dropped from the exported tables.

    ``domain_code`` = ``lithology * 4 + weathering`` for in-ground blocks, ``-1`` for air.
    """

    definition: BlockModelDefinition
    lithology: NDArray[np.int8]
    weathering: NDArray[np.int8]
    rotation_deg: float = 0.0
    name: str = "bukit-hijau"
    extra: dict[str, NDArray[np.float64]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Check the code arrays against the grid."""
        n = self.definition.n_blocks
        if self.lithology.shape != (n,) or self.weathering.shape != (n,):
            raise ValueError(f"code arrays must have {n} entries")

    @property
    def in_ground(self) -> NDArray[np.bool_]:
        """True for blocks below topography."""
        mask: NDArray[np.bool_] = (self.lithology != AIR) & (self.weathering != AIR)
        return mask

    @property
    def domain_code(self) -> NDArray[np.int16]:
        """Estimation domain code per block (-1 for air)."""
        code = self.lithology.astype(np.int16) * N_WEATHERING + self.weathering.astype(np.int16)
        return np.where(self.in_ground, code, -1).astype(np.int16)

    def volume_by_lithology(self) -> dict[str, float]:
        """In-ground volume in cubic metres per lithology code."""
        v = self.definition.block_volume
        return {
            code: float(np.count_nonzero(self.in_ground & (self.lithology == i)) * v)
            for i, code in enumerate(LITHOLOGY_CODES)
        }

    def table(self) -> dict[str, NDArray[np.generic]]:
        """Columns of the in-ground blocks (centroids, sizes, codes) as equally long arrays."""
        d = self.definition
        keep = self.in_ground
        c = d.centroids()[keep]
        lith = self.lithology[keep].astype(int)
        weath = self.weathering[keep].astype(int)
        n = int(keep.sum())
        cols: dict[str, NDArray[np.generic]] = {
            "xc": c[:, 0],
            "yc": c[:, 1],
            "zc": c[:, 2],
            "dx": np.full(n, d.dx),
            "dy": np.full(n, d.dy),
            "dz": np.full(n, d.dz),
            "lith": np.array(LITHOLOGY_CODES)[lith],
            "weath": np.array(WEATHERING_CODES)[weath],
            "lith_code": lith.astype(np.int16),
            "weath_code": weath.astype(np.int16),
            "domain_code": (lith * N_WEATHERING + weath).astype(np.int16),
        }
        for key, values in self.extra.items():
            cols[key] = values[keep]
        return cols
