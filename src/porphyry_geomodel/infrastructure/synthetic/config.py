"""Validated configuration of the synthetic generator (all values are fictional)."""

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MineGridConfig(_Model):
    """Local mine grid. The CRS chain to WGS 84 / UTM 50S is added in Phase 4.

    Coordinates are mine-grid metres with a false origin so no value is negative; RL equals
    elevation plus ``rl_offset`` so no level is negative. ``rotation_deg_to_utm`` documents the
    grid rotation used later by the similarity transform.
    """

    centre_e: float = 10000.0
    centre_n: float = 20000.0
    rl_offset: float = 1000.0
    rotation_deg_to_utm: float = 27.0


class TopographyConfig(_Model):
    """Smooth synthetic topography (RL, m)."""

    mean_rl: float = 1450.0
    slope_e: float = 0.02
    slope_n: float = -0.015
    amplitude: float = 14.0
    wavelength: float = 700.0


class StockConfig(_Model):
    """Diorite porphyry stock: elongated NW, steep, narrowing upward, blind (below topography)."""

    azimuth_deg: float = 315.0
    apex_rl: float = 1355.0
    a_min: float = 40.0
    b_min: float = 25.0
    a_max: float = 230.0
    b_max: float = 120.0
    growth_depth: float = 150.0
    drift_per_m: float = 0.10
    drift_azimuth_deg: float = 45.0


class HostConfig(_Model):
    """Two gently dipping andesitic units separated by a planar contact."""

    contact_rl: float = 1250.0
    dip_deg: float = 8.0
    dip_azimuth_deg: float = 70.0


class DykeConfig(_Model):
    """Late barren planar dyke cutting everything."""

    strike_deg: float = 45.0
    dip_deg: float = 80.0
    offset_e: float = -40.0
    offset_n: float = 60.0
    thickness_min: float = 10.0
    thickness_max: float = 20.0


class WeatheringConfig(_Model):
    """Weathering profile as depth below topography; thickness grows over the mineralised core."""

    leach_base_min: float = 6.0
    leach_base_max: float = 30.0
    oxide_thickness: float = 20.0
    supergene_thickness_min: float = 20.0
    supergene_thickness_max: float = 40.0
    leached_cu_factor: float = 0.12
    oxide_cu_factor: float = 0.7
    supergene_cu_min: float = 1.5
    supergene_cu_max: float = 2.2
    leached_au_factor: float = 1.15


class GradeConfig(_Model):
    """Grade trend, correlated lognormal residuals and sampling noise."""

    cu_background: float = 0.02
    cu_peak: float = 0.60
    au_background: float = 0.03
    au_peak: float = 0.60
    dyke_cu: float = 0.015
    dyke_au: float = 0.010
    r_ref_major: float = 200.0
    r_ref_minor: float = 110.0
    cu_core_radius: float = 1.0
    au_core_radius: float = 0.9
    sigma_cu: float = 0.42
    sigma_au: float = 0.45
    rho: float = 0.82
    range_major: float = 150.0
    range_minor: float = 80.0
    range_vertical: float = 180.0
    mode_no: int = Field(default=600, ge=50)
    nugget_sd: float = 0.15
    lab_sd: float = 0.03
    cu_max: float = 5.0
    au_max: float = 10.0
    cu_dl: float = 0.001
    au_dl: float = 0.005


class DrillingConfig(_Model):
    """Diamond drilling programme."""

    n_holes: int = Field(default=120, ge=2)
    pad_spacing: float = 90.0
    ellipse_major: float = 640.0
    ellipse_minor: float = 430.0
    dip_min: float = 55.0
    dip_max: float = 70.0
    depth_min: float = 250.0
    depth_max: float = 600.0
    survey_interval: float = 30.0
    sample_length: float = 2.0
    azimuth_step_sd: float = 0.6
    dip_step_sd: float = 0.4
    dip_flatten_per_station: float = 0.2
    log_resolution: float = 0.5
    start_date: str = "2024-02-01"


class CrmSpec(_Model):
    """Certified reference material (fictional values)."""

    crm_id: str
    cu_cert: float
    cu_sd: float
    au_cert: float
    au_sd: float


class QaqcConfig(_Model):
    """QA/QC insert rates and laboratory behaviour."""

    batch_size: int = Field(default=40, ge=10)
    crm_per_batch: int = 2
    blank_per_batch: int = 2
    duplicate_per_batch: int = 2
    crm_scatter_fraction: float = 0.6
    duplicate_sd: float = 0.08
    crms: tuple[CrmSpec, ...] = (
        CrmSpec(crm_id="CRM-L", cu_cert=0.25, cu_sd=0.006, au_cert=0.25, au_sd=0.012),
        CrmSpec(crm_id="CRM-M", cu_cert=0.60, cu_sd=0.014, au_cert=0.80, au_sd=0.030),
        CrmSpec(crm_id="CRM-H", cu_cert=1.20, cu_sd=0.030, au_cert=1.60, au_sd=0.060),
    )
    biased_cu_fraction: float = 0.12
    biased_au_fraction: float = 0.10
    contamination_cu: float = 0.05
    contamination_au: float = 0.10


class DefectCounts(_Model):
    """How many defects of each type are injected (each is recorded in the manifest)."""

    overlapping_interval: int = 6
    interval_gap: int = 6
    from_ge_to: int = 4
    interval_beyond_depth: int = 3
    missing_survey: int = 2
    duplicate_collar: int = 2
    duplicate_sample_id: int = 4
    bdl_string: int = 12
    sentinel_value: int = 6
    collar_elevation_outlier: int = 1
    biased_crm_batch: int = 1
    blank_contamination: int = 4
    elevation_shift_m: float = 85.0


class TruthConfig(_Model):
    """Regular grid on which the true grade field is written (for estimation validation)."""

    spacing: float = 10.0
    half_width: float = 600.0
    rl_min: float = 850.0
    rl_max: float = 1490.0


class SyntheticConfig(_Model):
    """Everything the generator needs; the seed makes every output reproducible."""

    seed: int = 20261210
    mine_grid: MineGridConfig = MineGridConfig()
    topography: TopographyConfig = TopographyConfig()
    stock: StockConfig = StockConfig()
    host: HostConfig = HostConfig()
    dyke: DykeConfig = DykeConfig()
    weathering: WeatheringConfig = WeatheringConfig()
    grade: GradeConfig = GradeConfig()
    drilling: DrillingConfig = DrillingConfig()
    qaqc: QaqcConfig = QaqcConfig()
    defects: DefectCounts = DefectCounts()
    truth: TruthConfig = TruthConfig()
