"""AC43: analytic signal and tilt derivative are computed from the gridded TMI, not relabelled."""

import numpy as np
import pytest

from porphyry_geomodel.domain.magnetics import analytic_signal
from porphyry_geomodel.infrastructure.mag_grid import magnetic_product_paths
from porphyry_geomodel.infrastructure.raster import read_geotiff
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace


def test_products_sit_next_to_the_tmi_grid_on_the_same_grid(gis_workspace: GisWorkspace) -> None:
    tmi_path = gc.gis_dir(gis_workspace.settings) / "geophys_mag_tmi.tif"
    as_path, tilt_path = magnetic_product_paths(tmi_path)
    assert as_path.name == "geophys_mag_as.tif"
    assert tilt_path.name == "geophys_mag_tilt.tif"
    g0, tmi, epsg0 = read_geotiff(tmi_path)
    g1, amp, epsg1 = read_geotiff(as_path)
    g2, tilt, _ = read_geotiff(tilt_path)
    assert g0 == g1 == g2
    assert epsg0 == epsg1 == gis_workspace.settings.gis.crs.utm_epsg
    assert np.array_equal(np.isfinite(tmi), np.isfinite(amp))
    assert np.nanmin(amp) >= 0.0
    assert np.nanmax(np.abs(tilt)) <= 90.0 + 1e-3


def test_analytic_signal_file_is_the_computed_field_of_the_tmi_grid(
    gis_workspace: GisWorkspace,
) -> None:
    s = gis_workspace.settings
    tmi_path = gc.gis_dir(s) / "geophys_mag_tmi.tif"
    grid, tmi, _ = read_geotiff(tmi_path)
    _, amp, _ = read_geotiff(magnetic_product_paths(tmi_path)[0])
    expected = analytic_signal(tmi, grid.cell, gc.mag_continuation_m(s))
    ok = np.isfinite(expected)
    assert np.allclose(amp[ok], expected[ok], rtol=1e-4, atol=1e-6)


def test_analytic_signal_peaks_near_the_prospect_centre(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    t = gc.build_transform(s)
    tmi_path = gc.gis_dir(s) / "geophys_mag_tmi.tif"
    grid, _, _ = read_geotiff(tmi_path)
    _, amp, _ = read_geotiff(magnetic_product_paths(tmi_path)[0])
    gx, gy = grid.centres()
    i = np.nanargmax(amp)
    assert np.hypot(gx.ravel()[i] - t.utm_e0, gy.ravel()[i] - t.utm_n0) < 250.0


def test_continuation_distance_is_half_the_line_spacing(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    assert gc.mag_continuation_m(s) == pytest.approx(0.5 * s.gis.surface.mag.line_spacing)
