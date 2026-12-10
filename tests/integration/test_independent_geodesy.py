"""Independent checks of PROJ and the WGS 84 route at the site (spec 004, AC66)."""

import numpy as np
import pytest
from pyproj import CRS, Geod, Proj, Transformer

from porphyry_geomodel.domain.plate_motion import EulerPole, site_velocity
from porphyry_geomodel.domain.transverse_mercator import WGS84, utm
from porphyry_geomodel.infrastructure.datums import PyprojDatumCatalogue

SITE = (114.93226, -1.98910)
SUND = EulerPole(0.047, -1.000, 0.975)  # ITRF2008-PMM, as distributed in PROJ's ITRF2008 file


def test_srgi2013_utm_50s_is_the_published_utm_definition_on_the_wgs84_ellipsoid() -> None:
    crs = CRS.from_epsg(9490)
    assert crs.ellipsoid is not None
    assert crs.ellipsoid.semi_major_metre == WGS84[0]
    assert crs.ellipsoid.inverse_flattening == pytest.approx(1.0 / WGS84[1], rel=1e-12)
    params = {p.name: p.value for p in crs.coordinate_operation.params}
    assert params["Longitude of natural origin"] == 117.0
    assert params["Scale factor at natural origin"] == 0.9996
    assert params["False easting"] == 500000.0
    assert params["False northing"] == 10000000.0


def test_hand_coded_transverse_mercator_agrees_with_proj_across_the_zone() -> None:
    tm, proj = utm(50, south=True), Proj(CRS.from_epsg(9490))
    worst = 0.0
    for lon in np.arange(114.0, 120.01, 0.5):
        for lat in np.arange(-8.0, 4.01, 0.5):
            e, n = tm.forward(float(lon), float(lat))
            pe, pn = proj(float(lon), float(lat))
            worst = max(worst, abs(e - pe), abs(n - pn))
            f = proj.get_factors(float(lon), float(lat))
            assert tm.point_scale(float(lon), float(lat)) == pytest.approx(
                f.meridional_scale, abs=1e-9
            )
            assert tm.convergence_deg(float(lon), float(lat)) == pytest.approx(
                f.meridian_convergence, abs=1e-8
            )
    assert worst < 1e-6  # metres: far below any survey tolerance


def test_the_site_velocity_matches_proj_itrf2008_sunda_rotation() -> None:
    lon, lat, h = *SITE, 500.0
    v = site_velocity(SUND, lon, lat, h)
    pipeline = Transformer.from_pipeline(
        "+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad "
        "+step +proj=cart +ellps=WGS84 +step +init=ITRF2008:SUND +t_epoch=2012.0 "
        "+step +inv +proj=cart +ellps=WGS84 +step +proj=unitconvert +xy_in=rad +xy_out=deg"
    )
    lon2, lat2, _, _ = pipeline.transform(lon, lat, h, 2026.94)
    az, _, dist = Geod(ellps="WGS84").inv(lon, lat, lon2, lat2)
    assert dist == pytest.approx(v.speed_m_per_yr * 14.94, abs=1e-3)
    assert az % 360.0 == pytest.approx(v.azimuth_deg, abs=0.05)
    assert v.speed_m_per_yr == pytest.approx(0.0314, abs=0.0005)


def test_the_static_wgs84_route_passes_through_a_null_dgn95_step() -> None:
    diff = PyprojDatumCatalogue().wgs84_difference(*SITE)
    assert diff.accuracy_m == pytest.approx(1.2)
    assert len(diff.steps) == 2
    first, second = diff.steps
    assert "DGN95 to WGS 84" in first.name
    assert first.is_null
    assert first.accuracy_m == pytest.approx(1.0)
    assert "DGN95 to SRGI2013" in second.name
    assert not second.is_null
    assert second.accuracy_m == pytest.approx(0.2)
    # the whole 0.18 m is the DGN95 -> SRGI2013 step applied to coordinates read as DGN95
    assert diff.horizontal_m == pytest.approx(0.183, abs=0.01)
    assert diff.horizontal_m < diff.accuracy_m
