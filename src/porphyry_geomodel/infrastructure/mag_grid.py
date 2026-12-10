"""Grids the ground magnetic readings to a GeoTIFF and derives analytic signal and tilt."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.gis_ports import MagReading
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.magnetics import analytic_signal, tilt_derivative
from porphyry_geomodel.infrastructure.raster import Grid, grid_points, write_geotiff


def magnetic_product_paths(tmi_path: Path) -> tuple[Path, Path]:
    """Analytic-signal and tilt-derivative GeoTIFFs that sit next to the TMI grid."""
    return (
        tmi_path.with_name(tmi_path.name.replace("_tmi", "_as")),
        tmi_path.with_name(tmi_path.name.replace("_tmi", "_tilt")),
    )


def grid_magnetics(
    readings: Sequence[MagReading],
    transform: MineGridTransform,
    utm_epsg: int,
    cell_m: float,
    path: Path,
    continuation_m: float = 0.0,
) -> Grid:
    """Cubic interpolation of the line data (cells outside the survey hull stay nodata).

    Also writes the analytic signal (nT/m) and the tilt derivative (degrees) computed from the
    grid, after upward continuation by ``continuation_m`` to suppress line-interpolation noise.
    The raw total field is not reduced to the pole: that is unstable at low magnetic latitude.
    """
    e, n = transform.to_utm(np.array([m.x for m in readings]), np.array([m.y for m in readings]))
    tmi = np.array([m.tmi_nt for m in readings])
    grid = Grid.covering(e, n, cell_m)
    data = grid_points(grid, e, n, tmi, method="cubic")
    write_geotiff(
        path, grid, data, utm_epsg, "Residual total magnetic intensity (nT), gridded line data"
    )
    as_path, tilt_path = magnetic_product_paths(path)
    write_geotiff(
        as_path,
        grid,
        analytic_signal(data, grid.cell, continuation_m),
        utm_epsg,
        "Analytic signal amplitude (nT/m) computed from the gridded residual TMI",
    )
    write_geotiff(
        tilt_path,
        grid,
        tilt_derivative(data, grid.cell, continuation_m),
        utm_epsg,
        "Tilt derivative (degrees) computed from the gridded residual TMI",
    )
    return grid
