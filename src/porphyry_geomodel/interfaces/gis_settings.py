"""Settings of the GIS, geoscience-database, targeting, mapping and field use cases (Phase 4a)."""

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.infrastructure.synthetic.surface_config import SurfaceSurveyConfig


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CrsSettings(_Model):
    """CRS chain. The UTM placement of the mine-grid reference point is FICTIONAL.

    The mine-grid reference point is the deposit centre (``synth.mine_grid.centre_*``); rotation
    and RL offset also come from ``synth.mine_grid`` so there is one source of truth.
    """

    utm_epsg: int = 32750  # WGS 84 / UTM zone 50S
    utm_e0: float = 790000.0
    utm_n0: float = 9540000.0
    scale: float = 1.0
    legacy_geographic_epsg: int = 4238  # ID74
    legacy_projected_epsg: int = 23890  # ID74 / UTM zone 50S
    legacy_operation_name: str = "ID74 to WGS 84 (3)"
    n_legacy_collars: int = 6
    roundtrip_tolerance_m: float = 0.001


class GeoDbSettings(_Model):
    """Project GeoPackage and the optional PostGIS target."""

    gpkg_name: str = "porphyry_geomodel.gpkg"
    trace_step_m: float = 10.0
    created: str | None = None  # ISO date for layer metadata; today when omitted
    postgis_dsn_env: str = "PGM_POSTGIS_DSN"  # the DSN is read from this environment variable


class GisSettings(_Model):
    """Phase 4a settings; every field has a documented default."""

    crs: CrsSettings = Field(default_factory=CrsSettings)
    surface: SurfaceSurveyConfig = Field(default_factory=SurfaceSurveyConfig)
    geodb: GeoDbSettings = Field(default_factory=GeoDbSettings)
