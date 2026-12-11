"""Composition helpers of the site geodesy shared by the data path and the GIS steps.

The mine grid is the least-squares Helmert fit to the control points (ADR-0012); the raw tables
are read through the site georeference, so validation, QA/QC, curation and targeting all receive
mine-grid positions, reduced levels and mine-grid azimuths (spec 004, AC64 and AC65).
"""

from datetime import date
from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.geomagnetic import GeomagneticReference
from porphyry_geomodel.domain.helmert import ControlPoint, HelmertFit, fit_helmert_2d
from porphyry_geomodel.domain.mine_grid_definition import MineGridDefinition
from porphyry_geomodel.infrastructure.crs_chain import LegacyDatumConfig, PyprojCrsChain
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.geoid import ProjGeoid
from porphyry_geomodel.infrastructure.georeference import SiteGeoreference
from porphyry_geomodel.infrastructure.grid_geometry import PyprojGridGeometry
from porphyry_geomodel.infrastructure.synthetic.delivery import DeliveryFrame
from porphyry_geomodel.interfaces.settings import Settings


def build_fit(settings: Settings) -> HelmertFit:
    """Least-squares 2D Helmert of the mine grid from the surveyed control points."""
    return fit_helmert_2d(
        [
            ControlPoint(p.point_id, p.mine_x, p.mine_y, p.utm_e, p.utm_n)
            for p in settings.gis.crs.control_points
        ]
    )


def build_transform(settings: Settings) -> MineGridTransform:
    """Mine grid <-> UTM similarity transform: the fitted result, anchored at the deposit centre."""
    g = settings.synth.mine_grid
    return build_fit(settings).to_transform(g.centre_e, g.centre_n, g.rl_offset)


def build_mine_grid_definition(settings: Settings) -> MineGridDefinition:
    """The fitted mine grid as a publishable definition (WKT2, PROJ pipeline, JSON)."""
    crs = settings.gis.crs
    return MineGridDefinition(
        name=settings.gis.mine_grid.name,
        fit=build_fit(settings),
        control_points=tuple(
            ControlPoint(p.point_id, p.mine_x, p.mine_y, p.utm_e, p.utm_n)
            for p in crs.control_points
        ),
        transform=build_transform(settings),
        utm_epsg=crs.utm_epsg,
        utm_name="SRGI2013 / UTM zone 50S",
    )


def build_crs_chain(settings: Settings) -> PyprojCrsChain:
    """pyproj adapter with the configured legacy datum operation."""
    c = settings.gis.crs
    return PyprojCrsChain(
        c.utm_epsg,
        LegacyDatumConfig(
            geographic_epsg=c.legacy_geographic_epsg,
            projected_epsg=c.legacy_projected_epsg,
            operation_name=c.legacy_operation_name,
        ),
    )


def build_geoid(settings: Settings) -> ProjGeoid:
    """EGM2008 geoid through PROJ from the committed grid crop."""
    v = settings.gis.vertical
    return ProjGeoid(v.grid_dir, v.vertical_epsg)


def build_site_georeference(settings: Settings) -> SiteGeoreference:
    """Fitted transform, convergence at the reference point, geoid and projection."""
    transform = build_transform(settings)
    chain = build_crs_chain(settings)
    lon, lat = chain.utm_to_geographic(np.array([transform.utm_e0]), np.array([transform.utm_n0]))
    factors = PyprojGridGeometry(settings.gis.crs.utm_epsg).factors(float(lon[0]), float(lat[0]))
    return SiteGeoreference(transform, factors.convergence_deg, build_geoid(settings), chain)


def raw_repository(settings: Settings, directory: Path | None = None) -> CsvDrillholeRepository:
    """The raw tables of ``settings.paths.raw_dir``, converted to the mine grid on load."""
    return CsvDrillholeRepository(
        directory or settings.paths.raw_dir, build_site_georeference(settings)
    )


def geomagnetic_reference(settings: Settings) -> GeomagneticReference:
    """The configured WMM-2025 query at the site with its secular variation (``gis.azimuth``)."""
    a = settings.gis.azimuth
    return GeomagneticReference(
        epoch=date.fromisoformat(a.date),
        declination_deg=a.declination_deg,
        inclination_deg=a.inclination_deg,
        total_field_nt=a.total_field_nt,
        declination_rate_deg_per_yr=a.secular_variation_deg_per_yr,
        inclination_rate_deg_per_yr=a.inclination_rate_deg_per_yr,
        total_field_rate_nt_per_yr=a.total_field_rate_nt_per_yr,
    )


def build_delivery_frame(settings: Settings) -> DeliveryFrame:
    """What the synthetic surveyors deliver in: the site georeference and the reference field."""
    return DeliveryFrame(build_site_georeference(settings), geomagnetic_reference(settings))
