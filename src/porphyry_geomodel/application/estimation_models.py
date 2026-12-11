"""Parameter objects and result objects of the estimation use cases."""

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.contact import BoundaryChoice, ContactProfile
from porphyry_geomodel.domain.declustering import DeclusterResult
from porphyry_geomodel.domain.estimate_validation import ErrorMetrics, SwathProfile
from porphyry_geomodel.domain.halo import DistanceProfile, HaloDistance, Trend
from porphyry_geomodel.domain.metallurgy import SpeciesRecovery
from porphyry_geomodel.domain.pit import PitEconomics
from porphyry_geomodel.domain.resource import (
    ClassificationRules,
    DensityTable,
    MetalPrices,
    ResourceRow,
    StatementRow,
)
from porphyry_geomodel.domain.statistics import Summary
from porphyry_geomodel.domain.top_cut import TopCutChoice, TopCutRules
from porphyry_geomodel.domain.variography import (
    ExperimentalVariogram,
    FitAssessment,
    UnfoldedFrame,
    VariogramModel,
)

if TYPE_CHECKING:  # the shell analysis imports the ports, which import these models
    from porphyry_geomodel.application.pit_constraints import ShellAnalysis

Array = NDArray[np.float64]
ELEMENTS = ("cu", "au")
UNITS = {"cu": "%", "au": "g/t"}


@dataclass(frozen=True)
class EdaParams:
    """Domaining statistics, declustering and capping."""

    decluster_sizes: tuple[float, ...] = (
        20.0,
        30.0,
        40.0,
        50.0,
        60.0,
        80.0,
        100.0,
        125.0,
        150.0,
        200.0,
    )
    decluster_z_factor: float = 1.0
    decluster_offsets: int = 16
    top_cut: TopCutRules = field(default_factory=TopCutRules)
    composite_length_m: float = 4.0
    min_length_fraction: float = 0.5  # shorter composites are excluded from estimation


@dataclass(frozen=True)
class VariographyParams:
    """Variography parameters (``docs/methodology.md`` section 7, ADR-0008).

    Orientation comes from variogram fans (horizontal, then the vertical plane of the best
    azimuth, then the plane across the major axis) unless ``use_fans`` is off, in which case
    ``azimuth_deg`` with zero plunge is used. Experimental variograms are normalised by the
    sample variance (sill = 1) and stop at ``lag_fraction`` of the domain extent along each axis.
    The nugget is fixed from the downhole variogram (pairs along the hole, ``downhole_lag_m``
    apart), never below the measurement error of the duplicates. A domain whose median
    intersected thickness is below ``thin_domain_m`` is a sheet: flat orientation, and its
    across-sheet range is bounded by its 90th-percentile thickness. ``experimental_schedule``
    lists (angle tolerance, largest lag) pairs tried narrowest first until a fit passes.
    ``zonal_range_m`` is the declared finite range of an axis along which the data resolve no
    range (a zonal structure, spec 005 AC94): it must lie beyond ``max_range_m``.
    """

    azimuth_deg: float = 315.0
    use_fans: bool = True
    fan_step_deg: float = 15.0
    fan_reference_m: float = 100.0
    fan_max_points: int = 3000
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
    #: shells around the stock: thin in the holes but never a flat sheet, so never unfolded
    shells: tuple[str, ...] = ("HALO_PROX",)
    max_points: int = 6000
    min_pairs: int = 30
    min_composites: int = 150
    structure_kind: str = "spherical"
    max_structures: int = 2
    allow_zonal: bool = True
    min_range_m: float = 5.0
    max_range_m: float = 600.0
    zonal_range_m: float = 10000.0
    sill_band: tuple[float, float] = (0.8, 1.2)
    max_misfit: float = 0.10
    bound_margin: float = 0.02
    seed: int = 20261210

    def __post_init__(self) -> None:
        """A zonal cap inside the fitted ranges could be mistaken for a fitted range."""
        if self.zonal_range_m <= self.max_range_m:
            raise ValueError(
                f"zonal_range_m ({self.zonal_range_m:g}) must exceed max_range_m "
                f"({self.max_range_m:g})"
            )


@dataclass(frozen=True)
class SearchParams:
    """Search ellipsoid (radii along the variogram axes) and neighbourhood rules.

    The axes are those of the variogram: ``rotation_axes(azimuth_deg, plunge_deg, rotation_deg)``.
    """

    radii: tuple[float, float, float]
    azimuth_deg: float
    min_samples: int = 4
    max_samples: int = 24
    max_per_hole: int = 4
    candidates: int = 64
    max_distance_m: float | None = None  # blocks farther than this from every sample are skipped
    plunge_deg: float = 0.0
    rotation_deg: float = 0.0


@dataclass(frozen=True)
class SearchRule:
    """How the search radii follow the variogram ranges.

    ``min_samples`` must exceed ``max_per_hole``, so that at least two holes inform every
    estimate (spec 004 AC74): one hole alone gives a block the grade of a single intersection.
    """

    factor: float = 1.0
    min_radius_m: float = 100.0
    max_radius_m: float = 300.0
    min_samples: int = 5
    max_samples: int = 24
    max_per_hole: int = 4
    candidates: int = 64
    max_distance_m: float = 150.0
    discretisation: tuple[int, int, int] = (2, 2, 2)
    idw_power: float = 2.0

    def __post_init__(self) -> None:
        """Reject a neighbourhood that one hole can fill on its own."""
        if self.min_samples <= self.max_per_hole:
            raise ValueError(
                f"min_samples ({self.min_samples}) must exceed max_per_hole "
                f"({self.max_per_hole}) so that at least two holes inform a block"
            )

    def params(self, model: VariogramModel) -> SearchParams:
        """Search parameters of a fitted model."""
        radii = tuple(
            float(np.clip(r * self.factor, self.min_radius_m, self.max_radius_m))
            for r in model.effective_ranges()
        )
        return SearchParams(
            radii=(radii[0], radii[1], radii[2]),
            azimuth_deg=model.azimuth_deg,
            min_samples=self.min_samples,
            max_samples=self.max_samples,
            max_per_hole=self.max_per_hole,
            candidates=self.candidates,
            max_distance_m=self.max_distance_m,
            plunge_deg=model.plunge_deg,
            rotation_deg=model.rotation_deg,
        )


@dataclass(frozen=True)
class KnaParams:
    """Candidates and decision rules of the kriging neighbourhood analysis (ADR-0009).

    Block size and largest neighbourhood are judged on ``n_test`` well-informed test positions
    per domain (sub-blocks within ``informed_m`` of a composite); the smallest neighbourhood on
    test positions anywhere in the domain (coverage). The parent sweep is repeated, for the
    record, on typical positions: the ``n_test`` sub-blocks whose distance to the nearest
    composite is closest to the median of the domain (spec 004 AC74). Minimum candidates not
    above the search's ``max_per_hole`` are skipped.
    """

    parent_sizes: tuple[tuple[float, float, float], ...] = (
        (10.0, 10.0, 10.0),
        (20.0, 20.0, 10.0),
        (30.0, 30.0, 10.0),
        (40.0, 40.0, 10.0),
        (50.0, 50.0, 10.0),
        (60.0, 60.0, 10.0),
    )
    max_samples: tuple[int, ...] = (8, 12, 16, 24, 32)
    min_samples: tuple[int, ...] = (5, 6, 8, 10, 12)
    discretisations: tuple[tuple[int, int, int], ...] = (
        (2, 2, 1),
        (3, 3, 1),
        (4, 4, 2),
        (5, 5, 2),
        (6, 6, 3),
        (8, 8, 4),
    )
    domains: tuple[str, ...] = ("POR_HYP", "HALO_PROX", "HALO_HYP")
    element: str = "cu"
    n_test: int = 500
    informed_m: float = 30.0
    efficiency_tolerance: float = 0.005
    slope_tolerance: float = 0.005
    min_slope: float = 0.9
    min_coverage: float = 0.95
    variance_tolerance: float = 0.01
    seed: int = 20261210


@dataclass(frozen=True)
class NeighbourhoodPlan:
    """Parent block, discretisation and neighbourhood used by the estimate."""

    parent_size: tuple[float, float, float]
    discretisation: tuple[int, int, int]
    min_samples: int
    max_samples: int


@dataclass(frozen=True)
class KnaRow:
    """Pooled metrics of one candidate of the kriging neighbourhood analysis."""

    stage: str  # "parent size", "max samples", "min samples" or "discretisation"
    parent_size: tuple[float, float, float]
    discretisation: tuple[int, int, int]
    min_samples: int
    max_samples: int
    n_test: int
    n_estimated: int
    slope_mean: float
    slope_median: float
    efficiency_mean: float
    mean_weight_mean: float
    negative_weight_mean: float
    block_variance_change: float = float("nan")  # discretisation stage: vs the finest
    chosen: bool = False


@dataclass(frozen=True)
class KnaResult:
    """Every candidate tried, the plan chosen and why."""

    rows: tuple[KnaRow, ...]
    plan: NeighbourhoodPlan
    reasons: tuple[str, ...]
    params: KnaParams
    #: stage -> which test positions it used (labels of the KNA figure)
    test_positions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ContactParams:
    """Contact analysis between two domains; ``mode`` "auto" lets the profile decide."""

    pair: tuple[str, str] = ("POR_HYP", "HALO_HYP")
    element: str = "cu"
    bin_m: float = 8.0
    max_m: float = 80.0
    jump_ratio: float = 0.5
    mode: str = "auto"  # "auto", "hard" or "soft"
    soft_distance_m: float = 40.0  # used when mode is "soft"


@dataclass(frozen=True)
class ContactResult:
    """Grade profiles across the contact, the boundary used and each composite's distance."""

    params: ContactParams
    profiles: dict[str, ContactProfile]
    choice: BoundaryChoice
    distance: dict[str, Array]  # signed along-hole distance per composite of each domain

    def shared(self, domain: str) -> tuple[str, NDArray[np.bool_]] | None:
        """The neighbour domain and which of its composites ``domain`` borrows (soft only)."""
        a, b = self.params.pair
        if self.choice.kind != "soft" or domain not in (a, b):
            return None
        other = b if domain == a else a
        d = self.distance[other]
        return other, np.isfinite(d) & (np.abs(d) <= self.choice.distance_m)


@dataclass(frozen=True)
class HaloParams:
    """Proximal-halo sub-domain (spec 004 AC70, ``domain.halo``).

    The distance is chosen from the profile of halo Cu against the 3D distance to the modelled
    stock (bins of ``bin_m`` to ``max_m``; ``fraction`` of the drop to the distal mean), unless
    ``distance_m`` states it.
    """

    enabled: bool = True
    fraction: float = 0.25
    bin_m: float = 10.0
    max_m: float = 300.0
    min_count: int = 20
    distance_m: float | None = None
    element: str = "cu"


@dataclass(frozen=True)
class HaloResult:
    """The proximal-halo distance, the evidence and the split of blocks and composites."""

    params: HaloParams
    distance_m: float  # 0: the halo is not split
    reason: str
    choice: HaloDistance | None
    profile: DistanceProfile
    definition: BlockModelDefinition
    block_distance: Array  # 3D distance of each block to the nearest stock block (m)
    proximal: NDArray[np.bool_]  # blocks within ``distance_m`` of the stock
    trends: tuple[tuple[str, Trend], ...]
    split_profiles: tuple[tuple[str, DistanceProfile], ...] = ()

    def distance_at(self, xyz: Array) -> Array:
        """Distance to the stock of the block holding each point (``nan`` outside the grid)."""
        idx = self.definition.indices_of(xyz)
        return np.where(idx >= 0, self.block_distance[np.maximum(idx, 0)], np.nan)

    def proximal_at(self, xyz: Array) -> NDArray[np.bool_]:
        """Whether each point lies in the proximal halo (by the block that holds it)."""
        if self.distance_m <= 0:
            return np.zeros(len(xyz), dtype=bool)
        d = self.distance_at(xyz)
        return np.isfinite(d) & (d <= self.distance_m)

    def apply(self, blocks: BlockModel) -> BlockModel:
        """The block model with ``stock_dist_m`` and the ``halo_prox`` flag."""
        extra = {
            **blocks.extra,
            "stock_dist_m": self.block_distance,
            "halo_prox": self.proximal.astype(float),
        }
        return replace(blocks, extra=extra)


@dataclass(frozen=True)
class ValidationParams:
    """Acceptance thresholds and swath slicing."""

    mean_tolerance: float = 0.05
    swath_width_m: float = 40.0
    min_swath_count: int = 5


@dataclass(frozen=True)
class SequentialCuSamples:
    """Sequential copper samples, located at their midpoints and coded by estimation domain."""

    xyz: Array
    domain: tuple[str, ...]
    f_as: Array  # CuAS / CuT
    f_cn: Array  # CuCN / CuT


@dataclass(frozen=True)
class SequentialCuPlan:
    """How sequential copper sets the metallurgical class and recovery of each block (AC72).

    In a domain with samples, the CuAS/CuT and CuCN/CuT ratios of a block are the inverse-
    distance average of up to ``max_samples`` samples of that domain within ``radius_m``; with
    fewer than ``min_samples`` there, the domain mean. Sequential copper is assayed on oxide and
    supergene material; a hypogene domain is assumed primary sulphide unless it holds at least
    ``min_domain_samples`` samples: a few samples logged hypogene at the base of the blanket
    cannot speak for the whole domain. All recoveries are illustrative.
    """

    samples: SequentialCuSamples
    recovery: SpeciesRecovery = field(default_factory=SpeciesRecovery)
    radius_m: float = 100.0
    max_samples: int = 8
    min_samples: int = 2
    min_domain_samples: int = 20


@dataclass(frozen=True)
class ResourceParams:
    """Classification rules, densities, prices and the cut-offs of the report."""

    rules: ClassificationRules = field(default_factory=ClassificationRules)
    density: DensityTable = field(default_factory=DensityTable)
    prices: MetalPrices = field(default_factory=MetalPrices)
    cutoffs_cu_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    curve_max_cu_pct: float = 1.0
    curve_step_cu_pct: float = 0.05
    smooth_classes: bool = True
    smoothing_passes: int = 2
    pit: PitEconomics = field(default_factory=PitEconomics)
    pit_cell_m: tuple[float, float, float] = (30.0, 30.0, 10.0)
    #: no block is estimated farther than this below the deepest composite of its domain within
    #: the search reach (``max_distance_m``) horizontally; ``None`` disables the limit (AC69).
    #: Default: half the 90 m nominal drill spacing.
    max_below_data_m: float | None = 45.0
    #: a block of these domains carries no class (it stays estimated, Unclassified) when no
    #: composite of its own domain lies within this 3D distance: there the modelled outline is
    #: extrapolated beyond the drilled intercepts (ADR-0026). Default: half the nominal 90 m
    #: drill spacing, the limit applied below the data. ``None`` disables the rule.
    support_max_distance_m: float | None = 45.0
    support_domains: tuple[str, ...] = ("POR_HYP",)
    depth_band_m: float = 100.0  # elevation bands of the class-by-depth table
    sequential: SequentialCuPlan | None = None  # None: recoveries by weathering zone only
    nsr_curve_max_usd_t: float = 40.0
    nsr_curve_step_usd_t: float = 2.0


@dataclass(frozen=True)
class DomainSamples:
    """The capped composites of one estimation domain.

    ``weights`` are the declustering weights multiplied by the composite length (normalised to
    sum to ``n``), so statistics are length-weighted. ``along_m`` is the composite midpoint
    depth along its hole (for downhole variograms and contact profiles).
    """

    domain: str
    xyz: Array
    hole_index: NDArray[np.int64]
    hole_ids: tuple[str, ...]
    values: dict[str, Array]  # capped grades, "cu" in % and "au" in g/t
    raw: dict[str, Array]
    weights: dict[str, Array]  # length x declustering weights per element (sum to n)
    lengths: Array = field(default_factory=lambda: np.zeros(0))
    along_m: Array = field(default_factory=lambda: np.zeros(0))

    @property
    def n(self) -> int:
        """Number of composites."""
        return len(self.xyz)


@dataclass(frozen=True)
class DuplicatePairs:
    """Field duplicates and their parent samples, located by hole and midpoint depth."""

    hole_ids: tuple[str, ...]
    depth_m: Array
    original: dict[str, Array]
    duplicate: dict[str, Array]

    def select(self, mask: NDArray[np.bool_]) -> "DuplicatePairs":
        """The pairs where ``mask`` is true."""
        idx = np.flatnonzero(mask)
        return DuplicatePairs(
            tuple(self.hole_ids[i] for i in idx),
            self.depth_m[idx],
            {k: v[idx] for k, v in self.original.items()},
            {k: v[idx] for k, v in self.duplicate.items()},
        )


@dataclass(frozen=True)
class DomainEda:
    """Statistics of one domain: raw, capped and declustered, with the capping thresholds."""

    domain: str
    n: int
    n_holes: int
    cap: dict[str, float | None]  # None: no cap needed (AC25)
    raw: dict[str, Summary]
    capped: dict[str, Summary]
    declustered: dict[str, Summary]
    decluster: dict[str, DeclusterResult]
    correlation: float  # Cu-Au on the capped composites, declustered
    top_cut: dict[str, TopCutChoice] = field(default_factory=dict)
    n_short_excluded: int = 0
    lengths: Summary | None = None


@dataclass(frozen=True)
class EdaResult:
    """EDA of every domain with composites."""

    domains: dict[str, DomainEda]
    samples: dict[str, DomainSamples]
    waste_composites: int
    top_cut_rules: TopCutRules = field(default_factory=TopCutRules)
    composite_length_m: float = 4.0
    min_length_m: float = 2.0


@dataclass(frozen=True)
class VariogramRequest:
    """Everything a fitter needs for one domain and element.

    ``nugget_floor`` is the measurement-error variance of a composite from the duplicates (in
    grade units squared, ``0`` when unknown). ``orientation`` fixes azimuth, plunge and rotation
    (for example to reuse the Cu orientation for Au); ``None`` lets the fitter search the fans.
    """

    domain: str
    element: str
    xyz: Array
    values: Array
    params: VariographyParams
    hole_index: NDArray[np.int64] = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    along_m: Array = field(default_factory=lambda: np.zeros(0))
    lengths: Array = field(default_factory=lambda: np.zeros(0))
    nugget_floor: float = 0.0
    orientation: tuple[float, float, float] | None = None
    thin: bool = False


@dataclass(frozen=True)
class Fan:
    """Continuity (pair-weighted mean normalised gamma up to a reference lag) per angle."""

    plane: str  # "horizontal", "vertical" or "across"
    angles_deg: Array
    score: Array
    chosen_deg: float


@dataclass(frozen=True)
class OrientationParams:
    """Fan against geological orientation, by leave-one-hole-out cross-validation (AC71).

    The fan orientation is kept only if its cross-validation RMSE is at least
    ``rmse_tolerance`` (relative) below that of the geological orientation; a tie goes to the
    geology, the prior. A fan whose score varies by less than ``weak_contrast`` of its largest
    value has no clear minimum. A fan whose angles within ``flat_tolerance`` (relative) of the
    lowest score span ``flat_span_deg`` or more has a flat bottom: its angle (for the vertical
    fan, the plunge) is undetermined over that span.
    """

    enabled: bool = True
    domains: tuple[str, ...] = ("POR_HYP", "HALO_PROX", "HALO_HYP", "SUPERGENE")
    element: str = "cu"
    geological: tuple[float, float, float] = (315.0, 0.0, 0.0)
    rmse_tolerance: float = 0.01
    weak_contrast: float = 0.10
    flat_tolerance: float = 0.01
    flat_span_deg: float = 30.0


@dataclass(frozen=True)
class OrientationCandidate:
    """Leave-one-hole-out cross-validation of one orientation."""

    label: str  # "fan" or "geological"
    orientation: tuple[float, float, float]
    n: int
    mean_error: float
    rmse: float
    slope: float
    ranges: tuple[float, float, float]
    passed: bool  # the variogram fit passed its acceptance criteria


@dataclass(frozen=True)
class OrientationRow:
    """The comparison for one domain and the choice."""

    domain: str
    element: str
    fan: OrientationCandidate | None  # None: the fit already uses the geological orientation
    geological: OrientationCandidate | None
    chosen: str
    reason: str
    contrasts: tuple[tuple[str, float, float], ...] = ()  # (fan plane, angle, contrast)
    weak: tuple[str, ...] = ()  # fan planes without a clear minimum
    spans: tuple[tuple[str, float, float], ...] = ()  # (fan plane, lowest, highest near-min angle)
    undetermined: tuple[str, ...] = ()  # fan planes with a flat bottom


@dataclass(frozen=True)
class OrientationResult:
    """Every domain compared."""

    rows: tuple[OrientationRow, ...]
    params: OrientationParams


@dataclass(frozen=True)
class FittedVariogram:
    """A fitted model with its experimental evidence and the acceptance of the fit.

    ``model`` is in grade units (used by kriging). ``experimental`` and ``downhole`` hold
    normalised semivariances (divided by ``sample_variance``); ``directions`` are the unit
    vectors of the experimental variograms, in the same order.
    """

    model: VariogramModel
    experimental: tuple[ExperimentalVariogram, ...]
    n_samples: int
    sample_variance: float
    borrowed_from: str | None = None
    directions: tuple[Array, ...] = ()
    downhole: ExperimentalVariogram | None = None
    fans: tuple[Fan, ...] = ()
    assessment: FitAssessment | None = None
    nugget_source: str = ""
    upper_bounds: tuple[float, float, float] = (0.0, 0.0, 0.0)
    thin: bool = False
    fit_window: tuple[NDArray[np.bool_], ...] = ()
    frame: UnfoldedFrame | None = None


@dataclass(frozen=True)
class NeighbourhoodMetrics:
    """Kriging-neighbourhood metrics of test blocks (``nan`` where a block is not estimated).

    ``slope``: slope of regression of the true on the estimated grade; ``efficiency``: kriging
    efficiency ``(BV - KV) / BV``; ``mean_weight``: weight simple kriging gives to the mean;
    ``negative_weight``: sum of the negative ordinary-kriging weights (``<= 0``).
    """

    slope: Array
    efficiency: Array
    mean_weight: Array
    negative_weight: Array
    n_samples: NDArray[np.int64]

    @property
    def estimated(self) -> NDArray[np.bool_]:
        """Blocks with an estimate."""
        return np.isfinite(self.slope)


@dataclass(frozen=True)
class EstimationRequest:
    """One domain, one element: the samples, the blocks and the rules."""

    domain: str
    element: str
    sample_xyz: Array
    sample_values: Array
    sample_holes: NDArray[np.int64]
    centroids: Array
    block_size: tuple[float, float, float]
    search: SearchParams
    model: VariogramModel | None = None
    discretisation: tuple[int, int, int] = (2, 2, 2)
    idw_power: float = 2.0


@dataclass(frozen=True)
class EstimationOutput:
    """Estimates for the requested blocks (``nan`` where the neighbourhood rules were not met)."""

    estimate: Array
    variance: Array
    slope: Array
    n_samples: NDArray[np.int64]
    n_holes: NDArray[np.int64]
    hole_distance: Array
    n_negative: int = 0
    #: kriging efficiency (BV - KV) / BV per block; ``None`` for estimators without a variance
    efficiency: Array | None = None


@dataclass(frozen=True)
class EstimationResult:
    """Block-aligned arrays (length = every block of the grid, ``nan`` where not estimated)."""

    domain_index: NDArray[np.int8]
    estimates: dict[str, dict[str, Array]]  # method -> element -> values
    variance: dict[str, Array]
    slope: dict[str, Array]
    n_samples: Array
    n_holes: Array
    hole_distance: Array
    class_code: Array
    density: Array
    models: dict[tuple[str, str], FittedVariogram]
    searches: dict[tuple[str, str], SearchParams]
    n_negative: dict[tuple[str, str], int]
    plan: NeighbourhoodPlan | None = None
    raw_class_code: Array | None = None  # before the smoothing of the classes
    boundary: BoundaryChoice | None = None
    #: distance below the deepest composite of the block's domain in its footprint (AC69)
    below_data_m: Array | None = None
    below_data_limit_m: float | None = None
    n_beyond_limit: int = 0  # sub-blocks left unestimated because they lie beyond the limit
    support_limit_m: float | None = None  # the intercept-support distance (ADR-0026)
    n_unsupported: int = 0  # estimated sub-blocks left unclassed by the support rule
    #: kriging efficiency per element at the support of the estimate (spec 005 AC95)
    efficiency: dict[str, Array] | None = None
    #: 3D distance (m) from the parent cell to the nearest composite the estimate uses
    nearest_m: Array | None = None
    #: the same distance in the metric of the domain's first-structure Cu ellipsoid (1 = on it)
    range_ratio: Array | None = None

    def estimated(self, element: str = "cu") -> NDArray[np.bool_]:
        """Blocks with an ordinary kriging estimate of the element."""
        mask: NDArray[np.bool_] = ~np.isnan(self.estimates["ok"][element])
        return mask


@dataclass(frozen=True)
class MeanCheck:
    """Global mean check of one domain and element (ADR-0007).

    ``passed`` is the AC9 gate: the kriged mean is within the tolerance of the nearest-neighbour
    (polygonal) declustered mean of the same estimated blocks; it counts only for the main domains
    (``gated``). The cell-declustered composite mean is kept as a secondary diagnostic with the
    chosen cell size and whether its size curve had an interior minimum. The ``informed_*``
    columns repeat the comparison on the blocks classified Inferred or better.
    """

    domain: str
    element: str
    n_blocks: int
    ok_mean: float
    nn_mean: float
    declustered_mean: float
    naive_mean: float
    relative_difference: float  # OK against the cell-declustered composite mean (diagnostic)
    passed: bool
    n_informed: int = 0
    informed_ok_mean: float = float("nan")
    informed_nn_mean: float = float("nan")
    informed_truth_mean: float = float("nan")
    informed_relative_difference: float = float("nan")  # OK against the cell-declustered mean
    ok_vs_nn: float = float("nan")  # (OK - NN) / NN on all estimated blocks: the gate
    informed_ok_vs_nn: float = float("nan")
    gated: bool = True
    cell_size_m: float = float("nan")
    interior_minimum: bool = False
    truth_mean: float = float("nan")  # true mean of all estimated blocks (validation only)


@dataclass(frozen=True)
class TruthComparison:
    """Errors of each method against the true field at the support of the estimate.

    ``support`` "parent": the truth is averaged over the sub-blocks of each parent cell and
    domain (the volume that inherits one estimate) and compared with that estimate.
    """

    domain: str
    element: str
    metrics: dict[str, ErrorMetrics]  # method -> metrics
    support: str = "parent"
    # "all", or a class ("Indicated", "Inferred"): is a class that grades higher better material
    # or a worse estimate? (spec 004 AC69)
    resource_class: str = "all"
    truth_mean: float = float("nan")  # mean true grade of the compared cells


@dataclass(frozen=True)
class CrossValidation:
    """Leave-one-hole-out errors of ordinary kriging at the composites of one domain.

    ``slope`` is the regression slope of the composite grade on its cross-validated estimate
    (1 means no conditional bias).
    """

    domain: str
    element: str
    metrics: ErrorMetrics
    slope: float


@dataclass(frozen=True)
class ValidationResult:
    """AC9 evidence."""

    mean_checks: tuple[MeanCheck, ...]
    truth: tuple[TruthComparison, ...]
    swaths: dict[tuple[str, str, str], SwathProfile]  # (domain, element, axis) -> profile
    truth_offset_max_m: float
    ok_beats_nn: dict[str, bool]
    truth_values: dict[str, Array] = field(default_factory=dict)  # block-aligned true grades
    cross_validation: tuple[CrossValidation, ...] = ()


@dataclass(frozen=True)
class PitSummary:
    """The illustrative RPEEE pit shell (ADR-0010)."""

    cell_size_m: tuple[float, float, float]
    n_cells: int
    total_tonnes: float  # in-ground tonnes inside the shell
    ore_tonnes: float  # reported material (classified, NSR at or above the cut-off)
    value_usd: float  # undiscounted, illustrative
    slope_deg: float
    cutoff_nsr: float

    @property
    def strip_ratio(self) -> float:
        """Waste tonnes per tonne of reported material."""
        return (
            (self.total_tonnes - self.ore_tonnes) / self.ore_tonnes
            if self.ore_tonnes
            else float("nan")
        )


@dataclass(frozen=True)
class MetallurgyRow:
    """Where the copper species of an estimation domain come from, and their tonnage means."""

    domain: str
    source: str
    n_samples: int
    n_blocks: int
    n_interpolated: int
    f_as: float
    f_cn: float
    cu_recovery: float
    au_recovery: float


@dataclass(frozen=True)
class NsrCurve:
    """Grade-tonnage curve on the statement basis: classified blocks inside the shell, by NSR."""

    cutoffs: Array  # US$/t
    tonnes: Array
    cu: Array
    au: Array
    cueq: Array
    nsr: Array
    statement_cutoff: float


@dataclass(frozen=True)
class DepthBandRow:
    """Reported tonnes and grade of one class in one elevation band (AC69)."""

    band: str
    resource_class: str
    tonnes: float
    cu_pct: float
    au_gpt: float
    nsr_usd_t: float
    below_data_m: float  # tonnage-weighted mean distance below the data


@dataclass(frozen=True)
class ClassProfile:
    """Where the reported tonnes of a class sit: the context of its grade (AC69)."""

    resource_class: str
    tonnes: float
    cu_pct: float
    stock_share: float  # fraction of the tonnes in the porphyry stock (POR_HYP)
    mean_rl: float
    below_data_m: float
    hole_distance_m: float
    nearest_m: float = float("nan")  # tonnage-weighted 3D distance to the nearest composite
    kriging_efficiency: float = float("nan")  # tonnage-weighted Cu kriging efficiency


@dataclass(frozen=True)
class ResourceResult:
    """AC10 tables."""

    rows: tuple[ResourceRow, ...]
    curve_cutoffs: Array
    curve_tonnes: Array
    curve_cu: Array
    curve_au: Array
    waste_tonnes: float
    unclassified_tonnes: float
    classification: dict[str, float]  # class name -> tonnes
    params: ResourceParams
    statement: tuple[StatementRow, ...] = ()
    pit: PitSummary | None = None
    metallurgy: tuple[MetallurgyRow, ...] = ()
    nsr_curve: NsrCurve | None = None
    depth_bands: tuple[DepthBandRow, ...] = ()
    class_profiles: tuple[ClassProfile, ...] = ()
    below_data_limit_m: float | None = None
    #: the shell without constraints, with each GIS constraint alone and with all of them (spec 005
    #: AC85); the statement and ``pit`` are those of the constrained shell
    shells: "ShellAnalysis | None" = None
