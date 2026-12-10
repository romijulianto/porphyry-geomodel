"""Geodesy of the site against PROJ: datum codes, geoid, scale, mine-grid fit, azimuths, legacy."""

import math
from pathlib import Path

import numpy as np
import pytest
from pyproj import Geod, Transformer

from porphyry_geomodel.application.geodesy_report import GeodesyReport
from porphyry_geomodel.domain.azimuth import InstrumentKind
from porphyry_geomodel.infrastructure.geoid import GeoidGridMissingError, ProjGeoid
from porphyry_geomodel.infrastructure.grid_geometry import PyprojGridGeometry
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace

ROOT = Path(__file__).resolve().parents[3]
GRID_DIR = ROOT / "data" / "reference" / "proj"
SITE = (114.93226, -1.98910)


@pytest.fixture(scope="module")
def report(gis_workspace: GisWorkspace) -> GeodesyReport:
    return gc.build_geodesy_report(gis_workspace.settings).execute()


def test_srgi2013_epsg_codes_come_from_the_database(report: GeodesyReport) -> None:
    d = report.datum
    assert (d.geographic_2d.epsg, d.geographic_3d.epsg, d.geocentric.epsg) == (9470, 9469, 9468)
    assert d.projected.epsg == 9490
    assert d.projected.name == "SRGI2013 / UTM zone 50S"
    assert d.reference_epoch == 2012.0
    assert d.compound is not None
    assert "INAGeoid2020" in d.compound.name


def test_the_static_wgs84_figure_is_a_routing_artefact_inside_its_own_accuracy(
    report: GeodesyReport,
) -> None:
    w = report.wgs84
    assert w.horizontal_m == pytest.approx(0.183, abs=0.02)
    assert w.accuracy_m == pytest.approx(1.2)
    assert any(step.is_null for step in w.steps)
    assert w.horizontal_m < (w.accuracy_m or 0.0)


def test_the_physical_difference_is_sunda_plate_motion_since_2012(report: GeodesyReport) -> None:
    v = report.plate_velocity
    assert v.speed_m_per_yr == pytest.approx(0.0314, abs=0.0005)
    assert v.azimuth_deg == pytest.approx(111.9, abs=0.5)
    de, dn = report.plate_displacement_m
    assert math.hypot(de, dn) == pytest.approx(0.469, abs=0.005)
    assert report.epoch_drift_m == pytest.approx(math.hypot(de, dn))


def test_the_report_never_adds_the_artefact_to_the_physical_effect(
    gis_workspace: GisWorkspace, report: GeodesyReport
) -> None:
    text = (gis_workspace.settings.paths.outputs_dir / "crs" / "geodesy_report.md").read_text(
        encoding="utf-8"
    )
    total = report.wgs84.horizontal_m + report.epoch_drift_m
    assert f"{total:.2f} m" not in text
    assert "0.63" not in text
    assert "null" in text
    assert "ITRF2008" in text
    assert "2012.0" in text
    assert "Peraturan BIG" in text


def test_fitted_scale_and_rotation_carry_standard_errors(
    gis_workspace: GisWorkspace, report: GeodesyReport
) -> None:
    fit = report.fit
    assert fit.scale_sd == pytest.approx(4.1e-6, abs=0.2e-6)
    assert fit.rotation_sd_deg == pytest.approx(0.000235, abs=0.00002)
    # the fitted scale is the PROJ combined factor within its standard error
    assert abs(report.fitted_vs_computed_scale_ppm) < fit.scale_sd * 1e6
    text = (gis_workspace.settings.paths.outputs_dir / "crs" / "geodesy_report.md").read_text(
        encoding="utf-8"
    )
    assert "+/- 4.1 ppm" in text


def test_hand_coded_transverse_mercator_reproduces_proj_at_the_control_points(
    report: GeodesyReport,
) -> None:
    check = report.tm_check
    assert len(check.rows) == len(report.fit.residuals) + 1  # control points and reference point
    assert check.max_position_m < 1e-6
    assert check.max_scale_difference < 1e-9


def test_the_magnetic_reference_is_the_same_wmm_query(report: GeodesyReport) -> None:
    d = report.declination
    assert (d.inclination_deg, d.total_field_nt) == (-18.999, 42080.0)
    assert "WMM-2025" in d.field_source


def test_geoid_undulation_is_egm2008_through_proj_and_nonzero() -> None:
    value = ProjGeoid(GRID_DIR).undulation(*SITE)
    assert value.vertical_epsg == 3855
    assert value.undulation_m == pytest.approx(47.67, abs=0.05)
    assert value.accuracy_m is not None


def test_national_geoid_grid_is_not_available_and_is_an_error_never_zero() -> None:
    # EPSG registers INAGeoid2020 v2 (EPSG:20036) with the grid INAGEOID2020v2.gtx, which PROJ
    # does not distribute: PROJ would fall back to a ballpark (zero) shift; the adapter refuses.
    with pytest.raises(GeoidGridMissingError, match="INAGeoid2020 v2"):
        ProjGeoid(None, vertical_epsg=20036)


def test_heights_are_consistent(report: GeodesyReport) -> None:
    assert report.ellipsoidal_height_m == pytest.approx(
        report.elevation_m + report.geoid.undulation_m
    )
    assert 400.0 < report.elevation_m < 500.0


def test_combined_scale_factor_matches_an_independent_computation(report: GeodesyReport) -> None:
    lon, lat = report.lon, report.lat
    # transverse Mercator point scale to second order in the distance from the central meridian
    k0, cm = 0.9996, 117.0
    e_prime2 = 0.00673949674  # second eccentricity squared of the WGS 84 ellipsoid
    c2 = math.cos(math.radians(lat)) ** 2
    k_series = k0 * (1 + (math.radians(lon - cm)) ** 2 * c2 * (1 + e_prime2 * c2) / 2)
    assert report.factors.scale == pytest.approx(k_series, abs=5e-7)
    assert report.factors.scale == pytest.approx(1.0002549, abs=1e-6)
    r, h = report.factors.radius_m, report.ellipsoidal_height_m
    assert report.elevation_factor == pytest.approx(r / (r + h), rel=1e-12)
    assert report.combined_factor == pytest.approx(report.factors.scale * r / (r + h), rel=1e-12)
    assert report.combined_factor == pytest.approx(1.000178, abs=5e-6)
    assert report.effect_per_km_m(report.combined_factor) == pytest.approx(0.178, abs=0.005)


def test_convergence_agrees_with_a_geodesic_construction(report: GeodesyReport) -> None:
    g = Geod(ellps="WGS84")
    t = Transformer.from_crs(9470, 9490, always_xy=True)
    e0, n0 = t.transform(report.lon, report.lat)
    lon1, lat1, _ = g.fwd(report.lon, report.lat, 0.0, 1000.0)
    e1, n1 = t.transform(lon1, lat1)
    grid_az_of_true_north = math.degrees(math.atan2(e1 - e0, n1 - n0))
    assert -report.factors.convergence_deg == pytest.approx(grid_az_of_true_north, abs=0.001)


def test_helmert_fit_recovers_the_design_with_millimetre_residuals(report: GeodesyReport) -> None:
    fit = report.fit
    assert len(fit.residuals) >= 3
    assert fit.rotation_deg == pytest.approx(27.0, abs=0.01)
    assert fit.rms_m < 0.02
    # the fitted scale is the ground-to-grid factor computed independently by PROJ
    assert abs(report.fitted_vs_computed_scale_ppm) < 20.0
    assert fit.to_transform(10000.0, 20000.0).scale == pytest.approx(fit.scale)


def test_the_transform_in_use_is_the_fitted_one(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    t = gc.build_transform(s)
    fit = gc.build_fit(s)
    assert t.rotation_deg == fit.rotation_deg
    assert t.scale == fit.scale
    assert (t.utm_e0, t.utm_n0) == pytest.approx((270000.0, 9780000.0), abs=0.02)


def test_azimuth_chain_uses_the_pyproj_convergence_and_the_dated_declination(
    report: GeodesyReport,
) -> None:
    c = report.chain
    assert c.convergence_deg == pytest.approx(0.0718, abs=2e-4)
    assert c.declination_deg == pytest.approx(0.286)
    assert report.declination.verified
    assert "WMM-2025" in report.declination.model
    gyro = c.instrument_to_mine(315.0, InstrumentKind.GYRO)
    magnetic = c.instrument_to_mine(315.0, InstrumentKind.MAGNETIC)
    assert magnetic - gyro == pytest.approx(0.286)
    assert gyro == pytest.approx(315.0 - 0.0718 - c.mine_rotation_deg, abs=2e-4)


def test_legacy_datums_cover_kalimantan_and_the_land_parcel_grid(report: GeodesyReport) -> None:
    cases = {c.key: c for c in report.legacy}
    assert set(cases) == {"id74", "gunung_segara", "dgn95_utm", "dgn95_tm3"}
    assert cases["gunung_segara"].geographic.epsg == 4613
    assert cases["gunung_segara"].projected.epsg == 2933
    assert cases["gunung_segara"].accuracy_m == pytest.approx(5.14, abs=0.05)
    assert cases["gunung_segara"].shift_m > 50.0
    assert cases["gunung_segara"].caveat
    assert cases["id74"].accuracy_m == pytest.approx(3.2, abs=0.01)
    assert 20.0 < cases["id74"].shift_m < 40.0
    assert cases["dgn95_utm"].accuracy_m == pytest.approx(0.2)
    assert cases["dgn95_tm3"].projected.epsg == 23837
    assert cases["dgn95_tm3"].point_scale_at_site == pytest.approx(0.99995, abs=1e-5)
    assert "EPSG:9472" in cases["dgn95_tm3"].authority_code


def test_report_file_is_written_with_the_numbers(
    gis_workspace: GisWorkspace, report: GeodesyReport
) -> None:
    text = (gis_workspace.settings.paths.outputs_dir / "crs" / "geodesy_report.md").read_text(
        encoding="utf-8"
    )
    assert "47.6" in text
    assert "Gunung Segara" in text or "Segara" in text
    assert "InaGeoid2020" in text or "INAGeoid2020" in text
    assert np.isfinite(report.fit.rms_m)


def test_grid_geometry_port_reports_the_projection_ellipsoid_radius() -> None:
    f = PyprojGridGeometry(9490).factors(*SITE)
    assert f.radius_m == pytest.approx(6_356_804.0, abs=50.0)
