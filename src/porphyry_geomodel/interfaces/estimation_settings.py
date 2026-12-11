"""Configuration of the Phase 3 steps: domaining, variography, kriging, validation, resource."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from porphyry_geomodel.application.estimation_models import (
    ContactParams,
    EdaParams,
    HaloParams,
    KnaParams,
    OrientationParams,
    ResourceParams,
    SearchRule,
    ValidationParams,
    VariographyParams,
)
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.metallurgy import SpeciesRecovery
from porphyry_geomodel.domain.pit import MetallurgicalRecovery, PitEconomics
from porphyry_geomodel.domain.resource import ClassificationRules, DensityTable, MetalPrices
from porphyry_geomodel.domain.top_cut import TopCutRules


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TopCutSettings(_Model):
    """Top-cut selection rules (ADR-0008, AC25)."""

    main_lower: float = 0.50
    main_upper: float = 0.95
    departure_log: float = 0.50
    decile_top: float = 0.40
    percentile_top: float = 0.10
    percentile_ratio: float = 2.0
    min_n: int = 30


class EdaSettings(_Model):
    """Declustering cell sizes, the top-cut rules and the short-composite limit."""

    decluster_sizes: tuple[float, ...] = (20, 30, 40, 50, 60, 80, 100, 125, 150, 200)
    decluster_z_factor: float = 1.0
    decluster_offsets: int = 16
    top_cut: TopCutSettings = Field(default_factory=TopCutSettings)
    min_length_fraction: float = 0.5


class VariographySettings(_Model):
    """Variography parameters (``VariographyParams``, ADR-0008)."""

    azimuth_deg: float = 315.0
    use_fans: bool = True
    fan_step_deg: float = 15.0
    fan_reference_m: float = 100.0
    lag_m: float = 20.0
    min_lag_m: float = 8.0
    lag_fraction: float = 0.5
    max_lags: int = 15
    angle_tolerance_deg: float = 22.5
    experimental_schedule: tuple[tuple[float, float], ...] = (
        (22.5, 20.0),
        (22.5, 40.0),
        (30.0, 30.0),
        (45.0, 20.0),
    )
    bandwidth_m: float = 60.0
    downhole_lag_m: float = 4.0
    downhole_lags: int = 15
    nugget_lags: int = 3
    samples_per_composite: float = 2.0
    thin_domain_m: float = 60.0
    unfold_thin: bool = True
    max_points: int = 6000
    min_pairs: int = 30
    min_composites: int = 150
    structure_kind: str = "spherical"
    max_structures: int = 2
    allow_zonal: bool = True
    min_range_m: float = 5.0
    max_range_m: float = 600.0
    # spec 005 AC94: the finite range of a zonal axis (no resolved range). 10 km keeps a
    # spherical structure within 4.5 % of zonal at the 300 m search reach; Datamine's own
    # zonal-anisotropy example uses the same value. Must exceed max_range_m.
    zonal_range_m: float = 10000.0
    sill_band: tuple[float, float] = (0.8, 1.2)
    max_misfit: float = 0.10
    bound_margin: float = 0.02


class SearchSettings(_Model):
    """Search ellipsoid and neighbourhood rules."""

    factor: float = 1.0
    min_radius_m: float = 100.0
    max_radius_m: float = 300.0
    min_samples: int = 5  # above max_per_hole: two holes inform every block (spec 004 AC74)
    max_samples: int = 24
    max_per_hole: int = 4
    candidates: int = 64
    max_distance_m: float = 150.0
    discretisation: tuple[int, int, int] = (2, 2, 2)
    idw_power: float = 2.0


class ValidationSettings(_Model):
    """Acceptance thresholds and swath slicing."""

    mean_tolerance: float = 0.05
    swath_width_m: float = 40.0
    min_swath_count: int = 5


class PitSettings(_Model):
    """Illustrative RPEEE pit economics (``PitEconomics``, ADR-0010)."""

    cell_m: tuple[float, float, float] = (30.0, 30.0, 10.0)
    payable: float = 0.90
    mining_usd_per_t: float = 2.0
    processing_usd_per_t: float = 8.0
    ga_usd_per_t: float = 1.0
    slope_deg: float = 45.0
    recoveries: dict[str, tuple[float, float]] = Field(
        default_factory=lambda: {
            "hypogene": (0.88, 0.70),
            "supergene": (0.80, 0.60),
            "oxide": (0.0, 0.0),
            "leached": (0.0, 0.0),
        }
    )
    # spec 005 AC85 (ADR-0027): surface constraints the shell may not cross, in the order they
    # are applied cumulatively; each is also applied alone. Empty: the shell of ADR-0010 alone.
    constraints: tuple[
        Literal["permit", "protection_forest", "river_buffer", "neighbour_permit"], ...
    ] = ("permit", "protection_forest", "river_buffer", "neighbour_permit")

    @field_validator("constraints")
    @classmethod
    def _each_once(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        repeated = sorted({k for k in value if value.count(k) > 1})
        if repeated:
            raise ValueError(f"constraint(s) {repeated} listed more than once")
        return value


class SequentialCuSettings(_Model):
    """Metallurgical class and recovery per block from sequential copper (spec 004 AC72).

    Recoveries are illustrative round numbers, not test work: flotation of the residual
    (primary sulphide) and cyanide-soluble (secondary sulphide) copper; acid-soluble copper does
    not float, and a block with ``soluble_limit`` or more of it has no route. A hypogene domain
    with fewer than ``min_domain_samples`` samples is assumed primary sulphide.
    """

    enabled: bool = True
    radius_m: float = 100.0
    max_samples: int = 8
    min_samples: int = 2
    min_domain_samples: int = 20
    primary_cu: float = 0.88
    secondary_cu: float = 0.80
    soluble_cu: float = 0.0
    primary_au: float = 0.70
    secondary_au: float = 0.60
    soluble_limit: float = 0.5

    def recovery(self) -> SpeciesRecovery:
        """The domain recovery table."""
        return SpeciesRecovery(
            self.primary_cu, self.secondary_cu, self.soluble_cu, self.primary_au,
            self.secondary_au, self.soluble_limit,
        )  # fmt: skip


class ResourceSettings(_Model):
    """Densities, classification rules, prices and cut-offs."""

    density_weathered: dict[str, float] = Field(
        default_factory=lambda: {"LCH": 2.30, "OXD": 2.40, "SUP": 2.50}
    )
    density_hypogene: dict[str, float] = Field(
        default_factory=lambda: {"AND": 2.70, "VCL": 2.60, "POR": 2.65, "DYK": 2.70}
    )
    # an estimation domain takes the mean of the curated density table from this count on;
    # below it, the assumed density above stays (and the report says so)
    density_min_measurements: int = Field(default=30, ge=2)
    # Classification (spec 005 AC95, ADR-0030). Indicated: holes in the neighbourhood, the
    # nearest composite inside the first-structure Cu ellipsoid (reduced distance <= the ratio;
    # a single-structure model takes this fraction of its ranges), Cu kriging efficiency and
    # slope of regression. The defaults come from the variograms and the KNA (half the
    # well-informed efficiency of 0.58; the slope at typical positions, 0.60), not from truth.
    indicated_min_holes: int = Field(default=2, ge=1)
    indicated_max_range_ratio: float = Field(default=1.0, gt=0.0)
    indicated_min_efficiency: float = 0.30
    indicated_min_slope: float = 0.60
    single_structure_fraction: float = Field(default=2.0 / 3.0, gt=0.0, le=1.0)
    # Inferred: holes in the neighbourhood and the nearest composite within one nominal drill
    # spacing (90 m), beyond the longest stock first-structure range (84 m). Beyond: unclassified
    inferred_min_holes: int = Field(default=2, ge=1)
    inferred_max_nearest_m: float = Field(default=90.0, gt=0.0)
    # Measured stays off (0): no grade-control drilling, no reconciliation
    measured_max_range_ratio: float = Field(default=0.0, ge=0.0)
    cu_usd_per_t: float = 9000.0
    au_usd_per_oz: float = 2300.0
    cu_recovery: float = 0.88
    au_recovery: float = 0.70
    cutoffs_cu_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    curve_max_cu_pct: float = 1.0
    curve_step_cu_pct: float = 0.05
    smooth_classes: bool = True
    smoothing_passes: int = 2
    pit: PitSettings = Field(default_factory=PitSettings)
    # AC69: no grade farther below the deepest composite of a block's domain (within the
    # search reach horizontally) than this; half the 90 m nominal drill spacing. null: no limit
    max_below_data_m: float | None = 45.0
    # ADR-0026: a block of these domains with no composite of its own domain within this 3D
    # distance stays estimated but Unclassified (the modelled outline is extrapolated there);
    # half the 90 m nominal drill spacing, as below the data. null: no rule
    support_max_distance_m: float | None = 45.0
    support_domains: tuple[str, ...] = ("POR_HYP",)
    depth_band_m: float = 100.0
    sequential_cu: SequentialCuSettings = Field(default_factory=SequentialCuSettings)
    nsr_curve_max_usd_t: float = 40.0
    nsr_curve_step_usd_t: float = 2.0

    @field_validator("support_domains")
    @classmethod
    def _known_domains(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = [d for d in value if d not in ALL_DOMAINS]
        if unknown:
            raise ValueError(f"unknown estimation domain(s) {unknown}; known: {list(ALL_DOMAINS)}")
        return value


class KnaSettings(_Model):
    """Kriging neighbourhood analysis candidates and rules (``KnaParams``, ADR-0009)."""

    enabled: bool = True
    parent_sizes: tuple[tuple[float, float, float], ...] = KnaParams().parent_sizes
    max_samples: tuple[int, ...] = KnaParams().max_samples
    min_samples: tuple[int, ...] = KnaParams().min_samples
    discretisations: tuple[tuple[int, int, int], ...] = KnaParams().discretisations
    domains: tuple[str, ...] = KnaParams().domains
    n_test: int = 500
    informed_m: float = 30.0
    efficiency_tolerance: float = 0.005
    slope_tolerance: float = 0.005
    min_slope: float = 0.9
    min_coverage: float = 0.95
    variance_tolerance: float = 0.01


class HaloSettings(_Model):
    """Proximal-halo sub-domain (``HaloParams``, spec 004 AC70)."""

    enabled: bool = True
    fraction: float = 0.25  # of the drop from the first bin to the distal mean
    bin_m: float = 10.0
    max_m: float = 300.0
    min_count: int = 20
    distance_m: float | None = None  # states the distance instead of reading it from the profile


class OrientationSettings(_Model):
    """Fan against geological orientation (``OrientationParams``, spec 004 AC71)."""

    enabled: bool = True
    domains: tuple[str, ...] = OrientationParams().domains
    rmse_tolerance: float = 0.01
    weak_contrast: float = 0.10
    flat_tolerance: float = 0.01
    flat_span_deg: float = 30.0


class ContactSettings(_Model):
    """Contact analysis between two domains (``ContactParams``).

    With the proximal halo split off, ``pair`` is analysed against the proximal halo and
    ``halo_pair`` (proximal / distal) is analysed as well.
    """

    pair: tuple[str, str] = ("POR_HYP", "HALO_HYP")
    halo_pair: tuple[str, str] = ("HALO_PROX", "HALO_HYP")
    bin_m: float = 8.0
    max_m: float = 80.0
    jump_ratio: float = 0.5
    mode: str = "auto"
    soft_distance_m: float = 40.0


class EstimationSettings(_Model):
    """All Phase 3 sections; every field has a documented default."""

    eda: EdaSettings = Field(default_factory=EdaSettings)
    variography: VariographySettings = Field(default_factory=VariographySettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    kna: KnaSettings = Field(default_factory=KnaSettings)
    contact: ContactSettings = Field(default_factory=ContactSettings)
    halo: HaloSettings = Field(default_factory=HaloSettings)
    orientation: OrientationSettings = Field(default_factory=OrientationSettings)
    validation: ValidationSettings = Field(default_factory=ValidationSettings)
    resource: ResourceSettings = Field(default_factory=ResourceSettings)
    docs_dir: str | None = None  # curated figures are copied here (for example docs/figures)
    ofr_file: Path = Path("data/external/PorCuTX2008.txt")

    def eda_params(self, composite_length_m: float) -> EdaParams:
        """Domain statistics parameters (the nominal length comes from the composite section)."""
        e = self.eda
        return EdaParams(
            decluster_sizes=e.decluster_sizes,
            decluster_z_factor=e.decluster_z_factor,
            decluster_offsets=e.decluster_offsets,
            top_cut=TopCutRules(**e.top_cut.model_dump()),
            composite_length_m=composite_length_m,
            min_length_fraction=e.min_length_fraction,
        )

    def variography_params(self, seed: int) -> VariographyParams:
        """Variography parameters."""
        return VariographyParams(**self.variography.model_dump(), seed=seed)

    def search_rule(self) -> SearchRule:
        """Search rule."""
        return SearchRule(**self.search.model_dump())

    def kna_params(self, seed: int) -> KnaParams:
        """Kriging neighbourhood analysis parameters."""
        data = self.kna.model_dump()
        data.pop("enabled")
        return KnaParams(**data, seed=seed)

    def contact_params(self) -> ContactParams:
        """Contact analysis parameters."""
        return ContactParams(**self.contact.model_dump(exclude={"halo_pair"}))

    def halo_params(self) -> HaloParams:
        """Proximal-halo parameters."""
        return HaloParams(**self.halo.model_dump())

    def orientation_params(self) -> OrientationParams:
        """Orientation test parameters (the geological azimuth is the variography's)."""
        o = self.orientation
        return OrientationParams(
            enabled=o.enabled,
            domains=o.domains,
            geological=(self.variography.azimuth_deg, 0.0, 0.0),
            rmse_tolerance=o.rmse_tolerance,
            weak_contrast=o.weak_contrast,
            flat_tolerance=o.flat_tolerance,
            flat_span_deg=o.flat_span_deg,
        )

    def validation_params(self) -> ValidationParams:
        """Validation parameters."""
        return ValidationParams(**self.validation.model_dump())

    def resource_params(self) -> ResourceParams:
        """Resource parameters."""
        r = self.resource
        return ResourceParams(
            rules=ClassificationRules(
                indicated_min_holes=r.indicated_min_holes,
                indicated_max_range_ratio=r.indicated_max_range_ratio,
                indicated_min_efficiency=r.indicated_min_efficiency,
                indicated_min_slope=r.indicated_min_slope,
                inferred_min_holes=r.inferred_min_holes,
                inferred_max_nearest_m=r.inferred_max_nearest_m,
                single_structure_fraction=r.single_structure_fraction,
                measured_max_range_ratio=r.measured_max_range_ratio,
            ),
            density=DensityTable(dict(r.density_weathered), dict(r.density_hypogene)),
            prices=MetalPrices(r.cu_usd_per_t, r.au_usd_per_oz, r.cu_recovery, r.au_recovery),
            cutoffs_cu_pct=r.cutoffs_cu_pct,
            curve_max_cu_pct=r.curve_max_cu_pct,
            curve_step_cu_pct=r.curve_step_cu_pct,
            smooth_classes=r.smooth_classes,
            smoothing_passes=r.smoothing_passes,
            pit=PitEconomics(
                cu_usd_per_t=r.cu_usd_per_t,
                au_usd_per_oz=r.au_usd_per_oz,
                payable=r.pit.payable,
                mining_usd_per_t=r.pit.mining_usd_per_t,
                processing_usd_per_t=r.pit.processing_usd_per_t,
                ga_usd_per_t=r.pit.ga_usd_per_t,
                slope_deg=r.pit.slope_deg,
                recoveries={k: MetallurgicalRecovery(*v) for k, v in r.pit.recoveries.items()},
            ),
            pit_cell_m=r.pit.cell_m,
            max_below_data_m=r.max_below_data_m,
            support_max_distance_m=r.support_max_distance_m,
            support_domains=r.support_domains,
            depth_band_m=r.depth_band_m,
            nsr_curve_max_usd_t=r.nsr_curve_max_usd_t,
            nsr_curve_step_usd_t=r.nsr_curve_step_usd_t,
        )
