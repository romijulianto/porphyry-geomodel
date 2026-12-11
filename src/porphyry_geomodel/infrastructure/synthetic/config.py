"""Validated configuration of the synthetic generator (all values are fictional)."""

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MineGridConfig(_Model):
    """Local mine grid of the synthetic data.

    Coordinates are mine-grid metres with a false origin so no value is negative; RL equals
    elevation plus ``rl_offset`` so no level is negative. ``rotation_deg_to_utm`` is the design
    rotation the synthetic surface surveys are laid out with; the CRS chain to SRGI2013 / UTM 50S
    uses the Helmert fit to ``gis.crs.control_points`` instead (ADR-0012).
    """

    centre_e: float = 10000.0
    centre_n: float = 20000.0
    rl_offset: float = 1000.0
    rotation_deg_to_utm: float = 27.0


class TopographyConfig(_Model):
    """Synthetic ridge-and-valley topography of a wet, rapidly eroding volcanic arc (RL, m).

    Relief over the 1.2 km model box is about 250-300 m: a regional slope plus a sinusoidal
    ridge system, not a flat plain.
    """

    mean_rl: float = 1450.0
    slope_e: float = 0.10
    slope_n: float = -0.08
    amplitude: float = 55.0
    wavelength: float = 650.0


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


class LatePhaseConfig(_Model):
    """Late, low-grade intrusive phase (PO2) that cuts the main stock and dilutes grade."""

    centre_u: float = 25.0  # offset from the stock axis along the long axis, m
    centre_v: float = -10.0  # offset along the short axis, m
    a: float = 75.0
    b: float = 48.0
    apex_rl: float = 1330.0
    cu_factor: float = 0.30
    au_factor: float = 0.40


class BrecciaConfig(_Model):
    """Hydrothermal breccia pipe (BRX) inside the main stock; matrix-rich, Cu-Au enriched.

    The pipe is cut off at the stock wall (it exists only where the stock does), so the single
    modelled stock surface is also the outer limit of the breccia.
    """

    centre_u: float = -60.0
    centre_v: float = 15.0
    radius: float = 30.0
    top_rl: float = 1290.0
    base_rl: float = 1000.0
    taper: float = 0.35  # fraction of the radius lost between the top and the base
    cu_factor: float = 1.45
    au_factor: float = 1.30


class FaultConfig(_Model):
    """One post-mineral normal fault; the hanging wall drops by ``throw_m`` (vertical offset).

    The fault runs parallel to the stock's long axis, ``distance_m`` from the axis on the side it
    dips toward, so it displaces the host contact and the dyke but not the mineralised stock.
    """

    enabled: bool = True
    distance_m: float = 175.0
    dip_deg: float = 70.0
    throw_m: float = 35.0


class DykeConfig(_Model):
    """Late barren planar dyke cutting everything."""

    strike_deg: float = 45.0
    dip_deg: float = 80.0
    offset_e: float = -40.0
    offset_n: float = 60.0
    thickness_min: float = 10.0
    thickness_max: float = 20.0


class WeatheringConfig(_Model):
    """Weathering profile controlled by a paleo-water-table surface that is flatter than the ground.

    Depth to the water table below the ground is ``topography - water_table`` where the water
    table follows only ``water_table_flatness`` of the topographic relief. The leached cap lies
    above the oxide zone, which ends at the water table; a thin, patchy supergene blanket sits just
    below it. Rapid erosion keeps every zone thin, and in valleys the profile is stripped.
    """

    water_table_flatness: float = 0.35
    water_table_drop_m: float = 35.0  # water table below the mean ground level
    oxide_thickness: float = 14.0
    leach_max_m: float = 38.0
    profile_max_m: float = 60.0  # oxide base never deeper than this below the ground
    supergene_max_m: float = 24.0
    supergene_presence: float = 0.55  # share of the mineralised area with a blanket
    patch_wavelength: float = 170.0
    leached_cu_factor: float = 0.25
    oxide_cu_factor: float = 0.7
    supergene_cu_min: float = 1.5
    supergene_cu_max: float = 2.2
    leached_au_factor: float = 1.15
    leached_cu_sigma: float = 1.4  # extra, independent Cu scatter where Cu is mobile (LCH, OXD)
    # Target Cu-Au correlation of the true (log) residuals by weathering zone.
    rho_hypogene: float = 0.82
    rho_supergene: float = 0.55
    rho_oxide: float = 0.25
    rho_leached: float = 0.10


class GradeConfig(_Model):
    """Grade trend, correlated lognormal residuals and sampling noise."""

    cu_background: float = 0.02
    cu_peak: float = 0.60
    au_background: float = 0.03
    au_peak: float = 0.60
    dyke_cu: float = 0.015
    dyke_au: float = 0.010
    # Lithology-bound grade: grade is highest inside the early porphyry (POR). At the contact it
    # steps down to ``contact_step_*`` of the in-stock value, then decays over ``halo_length_m``.
    contact_step_cu: float = 0.50
    contact_step_au: float = 0.62
    halo_length_m: float = 70.0
    contact_transition_m: float = 6.0  # the step is a smooth ramp this wide (core-scale support)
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
    # Short-scale (sample-support) variability: a mean-preserving lognormal factor per 2 m sample.
    # 0.35 gives a relative nugget of about 0.2-0.3 (stock) and 0.12-0.13 (halo) for 4 m Cu
    # composites, inside the 10-35 % of the sill assumed realistic for porphyry copper (spec 004
    # AC75; an assumption, not a value from a cited deposit). 0.15 gave 2-6 %: too smooth.
    # It acts at sample support only: the true block grades carry no nugget (it averages out).
    nugget_sd: float = 0.35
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
    rc_fraction: float = Field(default=0.2, ge=0.0, le=1.0)  # share of holes with an RC pre-collar
    rc_precollar_min: float = 36.0
    rc_precollar_max: float = 72.0
    collar_gps_sd: float = 0.6  # DGPS elevation scatter about the DTM, m
    run_length: float = 3.0
    rqd_threshold_cm: float = 10.0
    density_spacing_m: float = 10.0


class CrmSpec(_Model):
    """Certified reference material (fictional values)."""

    crm_id: str
    cu_cert: float
    cu_sd: float
    au_cert: float
    au_sd: float


class UmpireConfig(_Model):
    """The umpire check: a share of the pulps goes to a second laboratory (ADR-0031).

    The share is drawn inside each Cu grade stratum, so the check covers the whole grade range,
    and samples already on the re-assay list are not sent. The second laboratory has its own
    relative bias and its own precision (the log sd of its result about the true sample value);
    the values are assumed, small and stated in ``docs/data-quality.md``.
    """

    fraction: float = Field(default=0.05, ge=0.0, le=0.5)
    strata_cu_pct: tuple[float, ...] = (0.1, 0.3, 0.6)  # Cu grade class edges, percent
    min_per_stratum: int = Field(default=20, ge=1)
    batch_size: int = Field(default=200, ge=10)
    laboratory: str = "UMP"
    lab_method: str = "FA50-AAS / 4A-ICP"
    cu_method: str = "4A-ICP"
    au_method: str = "FA50-AAS"
    cu_bias: float = 0.015  # the umpire reads 1.5 % higher in Cu
    au_bias: float = -0.02  # and 2 % lower in Au
    cu_sd: float = 0.035
    au_sd: float = 0.05
    delay_days: int = 30  # dispatch after the routine batch was reported
    turnaround_days: int = 21


class QaqcConfig(_Model):
    """QA/QC insert rates and laboratory behaviour."""

    batch_size: int = Field(default=40, ge=10)
    crm_per_batch: int = 2
    blank_per_batch: int = 2
    crm_scatter_fraction: float = 0.6
    crms: tuple[CrmSpec, ...] = (
        CrmSpec(crm_id="CRM-L", cu_cert=0.25, cu_sd=0.006, au_cert=0.25, au_sd=0.012),
        CrmSpec(crm_id="CRM-M", cu_cert=0.60, cu_sd=0.014, au_cert=0.80, au_sd=0.030),
        CrmSpec(crm_id="CRM-H", cu_cert=1.20, cu_sd=0.030, au_cert=1.60, au_sd=0.060),
    )
    biased_cu_fraction: float = 0.12
    biased_au_fraction: float = 0.10
    contamination_cu: float = 0.05
    contamination_au: float = 0.10
    # Relative (log) sd of the three duplicate types: field (second half or quarter core),
    # coarse (crusher reject) and pulp (second split of the pulverised sample).
    field_duplicate_sd: float = 0.16
    coarse_duplicate_sd: float = 0.08
    pulp_duplicate_sd: float = 0.04
    field_duplicates_per_batch: int = 1
    coarse_duplicates_per_batch: int = 1
    pulp_duplicates_per_batch: int = 1
    lab_method: str = "FA30-AAS / 4A-ICP"
    cu_method: str = "4A-ICP"  # analytical method of each element (the lab_method is the package)
    au_method: str = "FA30-AAS"
    lab_name: str = "Laboratorium Fiktif Nusantara"
    shipping_days: int = 3  # dispatch precedes the laboratory's receipt by this many days
    # Re-assay of what QA/QC asked for (ADR-0031): same pulp, same laboratory, new batch with its
    # own CRMs. The relative sd is of the result about the true sample value (no bias).
    reassay_sd: float = 0.03
    reassay_delay_days: int = 14  # dispatch after the original batch was reported
    reassay_turnaround_days: int = 14
    # The laboratory's own repeat of a pulp in the same batch (result type ``duplicate``).
    lab_repeat_fraction: float = Field(default=0.02, ge=0.0, le=0.2)
    lab_repeat_sd: float = 0.025
    umpire: UmpireConfig = UmpireConfig()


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
    crm_mislabel: int = 2
    elevation_shift_m: float = 85.0


class LoggingConfig(_Model):
    """Geologist logging behaviour: errors cluster at contacts (within ``band_m`` of a true change).

    At each logging step inside the band a code is replaced, with probability ``*_error_rate``, by
    the code on the other side of the contact. The result is displaced contacts and short
    misclassified intervals, the way real core logs differ from the true geology.
    """

    band_m: float = 3.0
    lithology_error_rate: float = 0.20
    weathering_error_rate: float = 0.35
    alteration_error_rate: float = 0.45


class CoreConfig(_Model):
    """Core recovery, RQD, density, and unsampled intervals from core loss."""

    recovery_fresh_mean: float = 97.0
    recovery_leached_mean: float = 62.0
    recovery_leached_sd: float = 22.0
    unsampled_below_pct: float = 25.0  # a sample with core recovery below this is not sampled
    rqd_fresh_mean: float = 84.0
    rqd_leached_mean: float = 38.0
    density_fresh: float = 2.72
    density_porphyry_delta: float = 0.02
    density_leached: float = 2.05
    density_oxide: float = 2.25
    density_supergene: float = 2.58
    density_sd: float = 0.05
    # weathering zones whose core is porous (vuggy, friable): waxed before the Archimedes weighing.
    # The choice is made from the rock, not from the density it is meant to measure (AC76).
    porous_zones: tuple[str, ...] = ("LCH", "OXD")


class ChemistryConfig(_Model):
    """Mo, S and sequential copper (CuAS, CuCN) behaviour."""

    mo_background_ppm: float = 3.0
    mo_peak_ppm: float = 90.0
    mo_ring_radius: float = 0.85
    mo_ring_width: float = 0.55
    mo_sigma: float = 0.5
    s_potassic_pct: float = 1.4
    s_phyllic_pct: float = 4.2
    s_argillic_pct: float = 2.0
    s_propylitic_pct: float = 0.8
    s_unaltered_pct: float = 0.15
    s_sigma: float = 0.35
    seq_cu_min_cu_pct: float = 0.05  # sequential Cu is run on oxide and supergene samples only


class TruthConfig(_Model):
    """Regular grid on which the true grade field is written (for estimation validation)."""

    spacing: float = 10.0
    half_width: float = 600.0
    rl_min: float = 850.0
    rl_max: float = 1640.0


class SurveyDeliveryConfig(_Model):
    """How the surveyors deliver collars and downhole readings (spec 004, AC64 and AC65).

    Collars are picked up by GNSS (DGPS for the earliest holes, before the RTK base was set up)
    and delivered on SRGI2013 / UTM 50S with ellipsoidal heights. Each hole is surveyed with one
    instrument: a magnetic single-shot during drilling, a magnetic multishot or a north-seeking
    gyro at the end of the hole. Magnetite in the potassic core disturbs some magnetic stations.
    The accuracies are illustrative 1-sigma values typical of each method class, not a vendor
    specification.
    """

    dgps_fraction: float = Field(default=0.15, ge=0.0, le=1.0)  # earliest holes, by DGPS
    rtk_accuracy_m: float = 0.02
    rtk_accuracy_v_m: float = 0.03
    dgps_accuracy_m: float = 0.5
    dgps_accuracy_v_m: float = 1.0
    pickup_lag_days: int = Field(default=3, ge=0)  # collar pickup after the end of the hole
    drill_rate_m_per_day: float = Field(default=35.0, gt=0)
    gyro_fraction: float = Field(default=0.3, ge=0.0, le=1.0)  # holes surveyed by gyro
    multishot_fraction: float = Field(default=0.5, ge=0.0, le=1.0)  # of the magnetic holes
    disturbance_probability: float = Field(default=0.6, ge=0.0, le=1.0)  # magnetic station in POT
    disturbance_min_nt: float = Field(default=600.0, gt=0)
    disturbance_max_nt: float = Field(default=5000.0, gt=0)
    field_noise_nt: float = Field(default=15.0, ge=0)  # magnetometer noise, total field
    dip_noise_deg: float = Field(default=0.05, ge=0)  # magnetometer noise, field dip


class SyntheticConfig(_Model):
    """Everything the generator needs; the seed makes every output reproducible."""

    seed: int = 20261210
    mine_grid: MineGridConfig = MineGridConfig()
    topography: TopographyConfig = TopographyConfig()
    stock: StockConfig = StockConfig()
    host: HostConfig = HostConfig()
    dyke: DykeConfig = DykeConfig()
    late_phase: LatePhaseConfig = LatePhaseConfig()
    breccia: BrecciaConfig = BrecciaConfig()
    fault: FaultConfig = FaultConfig()
    weathering: WeatheringConfig = WeatheringConfig()
    grade: GradeConfig = GradeConfig()
    drilling: DrillingConfig = DrillingConfig()
    logging: LoggingConfig = LoggingConfig()
    core: CoreConfig = CoreConfig()
    chemistry: ChemistryConfig = ChemistryConfig()
    qaqc: QaqcConfig = QaqcConfig()
    defects: DefectCounts = DefectCounts()
    delivery: SurveyDeliveryConfig = SurveyDeliveryConfig()
    truth: TruthConfig = TruthConfig()
