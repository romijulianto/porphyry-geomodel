"""Grids the ground magnetic readings to a GeoTIFF in the project UTM CRS."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.gis_ports import MagReading
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.raster import Grid, grid_points, write_geotiff


def grid_magnetics(
    readings: Sequence[MagReading],
    transform: MineGridTransform,
    utm_epsg: int,
    cell_m: float,
    path: Path,
) -> Grid:
    """Cubic interpolation of the line data (cells outside the survey hull stay nodata)."""
    e, n = transform.to_utm(np.array([m.x for m in readings]), np.array([m.y for m in readings]))
    tmi = np.array([m.tmi_nt for m in readings])
    grid = Grid.covering(e, n, cell_m)
    data = grid_points(grid, e, n, tmi, method="cubic")
    write_geotiff(
        path, grid, data, utm_epsg, "Residual total magnetic intensity (nT), gridded line data"
    )
    return grid
