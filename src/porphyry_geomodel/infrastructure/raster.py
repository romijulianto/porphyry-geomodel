"""GeoTIFF helpers (rasterio): grid scattered values on a UTM grid, write and read rasters."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from numpy.typing import NDArray
from rasterio.transform import Affine, from_origin
from scipy.interpolate import griddata

Array = NDArray[np.float64]
NODATA = -9999.0


@dataclass(frozen=True)
class Grid:
    """A north-up raster grid: origin at the top-left corner, square cells, row 0 = north."""

    west: float
    north: float
    cell: float
    nx: int
    ny: int

    @property
    def transform(self) -> Affine:
        """Affine transform for rasterio."""
        return from_origin(self.west, self.north, self.cell, self.cell)

    def centres(self) -> tuple[Array, Array]:
        """Cell-centre coordinate arrays ``(easting, northing)`` of shape ``(ny, nx)``."""
        xs = self.west + (np.arange(self.nx) + 0.5) * self.cell
        ys = self.north - (np.arange(self.ny) + 0.5) * self.cell
        gx, gy = np.meshgrid(xs, ys)
        return gx, gy

    @classmethod
    def covering(cls, e: Array, n: Array, cell: float) -> "Grid":
        """Smallest grid aligned to multiples of ``cell`` that covers the points."""
        west = float(np.floor(e.min() / cell) * cell)
        east = float(np.ceil(e.max() / cell) * cell)
        south = float(np.floor(n.min() / cell) * cell)
        north = float(np.ceil(n.max() / cell) * cell)
        return cls(west, north, cell, round((east - west) / cell), round((north - south) / cell))


def grid_points(grid: Grid, e: Array, n: Array, values: Array, method: str = "cubic") -> Array:
    """Interpolate scattered values on the grid; cells outside the data hull are NaN."""
    gx, gy = grid.centres()
    out = griddata((e, n), values, (gx, gy), method=method)
    return np.asarray(out, dtype=float)


def write_geotiff(path: Path, grid: Grid, data: Array, epsg: int, description: str = "") -> None:
    """Write one float32 band (NaN stored as ``-9999`` nodata) with the CRS declared."""
    path.parent.mkdir(parents=True, exist_ok=True)
    band = np.where(np.isfinite(data), data, NODATA).astype("float32")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=grid.ny,
        width=grid.nx,
        count=1,
        dtype="float32",
        crs=f"EPSG:{epsg}",
        transform=grid.transform,
        nodata=NODATA,
        compress="deflate",
    ) as dst:
        dst.write(band, 1)
        if description:
            dst.update_tags(DESCRIPTION=description, SYNTHETIC="true")


def read_geotiff(path: Path) -> tuple[Grid, Array, int | None]:
    """Read band 1 (nodata as NaN), the grid and the EPSG code."""
    with rasterio.open(path) as src:
        data = src.read(1).astype(float)
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        t = src.transform
        grid = Grid(t.c, t.f, t.a, src.width, src.height)
        epsg = src.crs.to_epsg() if src.crs else None
    return grid, data, epsg
