"""Settings of the GIS, geoscience-database, targeting, mapping and field use cases (Phase 4a)."""

from pathlib import Path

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
    utm_e0: float = 520000.0
    utm_n0: float = 9830000.0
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
    postgis_dsn_env: str = "PGM_POSTGIS_URL"  # the DSN is read from this environment variable


class TargetingSettings(_Model):
    """Fuzzy prospectivity parameters (expert weights, set before looking at the validation)."""

    weights: dict[str, float] = {
        "geochem": 0.35,
        "magnetic": 0.25,
        "contact": 0.30,
        "structure": 0.10,
    }
    gamma: float = 0.8
    geochem_z_low: float = 0.5
    geochem_z_high: float = 3.0
    mag_low_nt: float = 20.0
    mag_high_nt: float = 250.0
    contact_zero_m: float = 300.0
    structure_zero_m: float = 400.0
    threshold: float = 0.5
    min_area_ha: float = 1.0
    max_targets: int = 5
    truth_cu_threshold_pct: float = 0.30  # true footprint: mean Cu above this ...
    truth_window_m: float = 100.0  # ... in the top 100 m below the stock apex
    min_auc: float = 0.80


class PermitSettings(_Model):
    """A fictional IUP-style exploration permit, designed in the mine grid around the prospect."""

    permit_id: str = "IUP-EXP-0001-FICTIONAL"
    # (east, north) offsets in mine-grid metres from the deposit centre, clockwise from the SW
    vertices_mine: list[tuple[float, float]] = [
        (-1100.0, -900.0),
        (-250.0, -950.0),
        (350.0, -1000.0),
        (1000.0, -850.0),
        (1150.0, -100.0),
        (1100.0, 700.0),
        (500.0, 900.0),
        (-300.0, 950.0),
        (-1000.0, 850.0),
        (-1150.0, 100.0),
    ]


class MapsSettings(_Model):
    """A3 layouts and the public data they use."""

    dpi: int = 150
    small_dpi: int = 50
    maps_dir: Path | None = None  # default: <outputs_dir>/maps
    figures_dir: Path | None = Path("docs/figures")  # small PNG copies; null to skip
    external_dir: Path = Path("data/external")
    download: bool = (
        True  # fetch missing public data (checksummed); false = never touch the network
    )


class FieldSettings(_Model):
    """Field mapping template, sample dataset and import limits (UC-7)."""

    field_dir: Path | None = None  # default: <outputs_dir>/field
    seed: int = 20260314
    survey_date: str = "2026-03-14"  # ISO date of the sample survey
    n_outcrop: int = 12
    n_rockchip: int = 10
    n_soil_rows: int = 4
    n_soil_cols: int = 5
    max_distance_m: float = 5000.0  # accepted distance of a record from the project centre


class SectionSettings(_Model):
    """A section line in plan: ``offset_m`` along the stock elongation (N315) from the centre."""

    section_id: str
    offset_m: float
    azimuth_deg: float = 45.0  # direction of the line, perpendicular to the elongation
    half_length_m: float = 600.0


class BlockLayerSettings(_Model):
    """Which block model products go into the project GeoPackage (kept small on purpose)."""

    min_cu_pct: float = 0.1
    stride: int = 2  # every n-th block along each axis: a 10 m model becomes a 20 m grid
    contour_levels_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    slice_interval_m: float = 100.0
    sections: list[SectionSettings] = [
        SectionSettings(section_id="SEC-A", offset_m=-150.0),
        SectionSettings(section_id="SEC-B", offset_m=0.0),
        SectionSettings(section_id="SEC-C", offset_m=150.0),
    ]


class GisSettings(_Model):
    """Phase 4a settings; every field has a documented default."""

    crs: CrsSettings = Field(default_factory=CrsSettings)
    surface: SurfaceSurveyConfig = Field(default_factory=SurfaceSurveyConfig)
    geodb: GeoDbSettings = Field(default_factory=GeoDbSettings)
    targeting: TargetingSettings = Field(default_factory=TargetingSettings)
    permit: PermitSettings = Field(default_factory=PermitSettings)
    maps: MapsSettings = Field(default_factory=MapsSettings)
    field: FieldSettings = Field(default_factory=FieldSettings)
    blocks: BlockLayerSettings = Field(default_factory=BlockLayerSettings)
