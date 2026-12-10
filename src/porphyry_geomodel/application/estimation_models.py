"""Parameter objects and result objects of the estimation use cases."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.declustering import DeclusterResult
from porphyry_geomodel.domain.estimate_validation import ErrorMetrics, SwathProfile
from porphyry_geomodel.domain.resource import (
    ClassificationRules,
    DensityTable,
    MetalPrices,
    ResourceRow,
)
from porphyry_geomodel.domain.statistics import Summary
from porphyry_geomodel.domain.variography import ExperimentalVariogram, VariogramModel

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
    cap_cu_percentile: float = 99.5
    cap_au_percentile: float = 99.5
    cap_min_count: int = 30


@dataclass(frozen=True)
class VariographyParams:
    """Experimental variogram and fitting parameters (see ``docs/methodology.md``)."""

    azimuth_deg: float = 315.0
    lag_m: float = 20.0
    n_lags: int = 15
    vertical_lag_m: float = 8.0
    n_vertical_lags: int = 30
    angle_tolerance_deg: float = 22.5
    bandwidth_m: float = 60.0
    max_points: int = 6000
    min_pairs: int = 30
    min_composites: int = 150
    structure_kind: str = "spherical"
    max_structures: int = 2
    min_range_m: float = 10.0
    max_range_m: float = 500.0
    max_sill_ratio: float = 1.2  # total sill <= ratio x sample variance (penalised)
    seed: int = 20261210


@dataclass(frozen=True)
class SearchParams:
    """Search ellipsoid (radii along the variogram axes) and neighbourhood rules."""

    radii: tuple[float, float, float]
    azimuth_deg: float
    min_samples: int = 4
    max_samples: int = 24
    max_per_hole: int = 4
    candidates: int = 64
    max_distance_m: float | None = None  # blocks farther than this from every sample are skipped


@dataclass(frozen=True)
class SearchRule:
    """How the search radii follow the variogram ranges."""

    factor: float = 1.0
    min_radius_m: float = 100.0
    max_radius_m: float = 300.0
    min_samples: int = 4
    max_samples: int = 24
    max_per_hole: int = 4
    candidates: int = 64
    max_distance_m: float = 150.0
    discretisation: tuple[int, int, int] = (2, 2, 2)
    idw_power: float = 2.0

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
        )


@dataclass(frozen=True)
class ValidationParams:
    """Acceptance thresholds and swath slicing."""

    mean_tolerance: float = 0.05
    swath_width_m: float = 40.0
    min_swath_count: int = 5


@dataclass(frozen=True)
class ResourceParams:
    """Classification rules, densities, prices and the cut-offs of the report."""

    rules: ClassificationRules = field(default_factory=ClassificationRules)
    density: DensityTable = field(default_factory=DensityTable)
    prices: MetalPrices = field(default_factory=MetalPrices)
    cutoffs_cu_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    curve_max_cu_pct: float = 1.0
    curve_step_cu_pct: float = 0.05


@dataclass(frozen=True)
class DomainSamples:
    """The capped composites of one estimation domain."""

    domain: str
    xyz: Array
    hole_index: NDArray[np.int64]
    hole_ids: tuple[str, ...]
    values: dict[str, Array]  # capped grades, "cu" in % and "au" in g/t
    raw: dict[str, Array]
    weights: dict[str, Array]  # declustering weights per element (sum to n)

    @property
    def n(self) -> int:
        """Number of composites."""
        return len(self.xyz)


@dataclass(frozen=True)
class DomainEda:
    """Statistics of one domain: raw, capped and declustered, with the capping thresholds."""

    domain: str
    n: int
    n_holes: int
    cap: dict[str, float]
    raw: dict[str, Summary]
    capped: dict[str, Summary]
    declustered: dict[str, Summary]
    decluster: dict[str, DeclusterResult]
    correlation: float  # Cu-Au on the capped composites, declustered


@dataclass(frozen=True)
class EdaResult:
    """EDA of every domain with composites."""

    domains: dict[str, DomainEda]
    samples: dict[str, DomainSamples]
    waste_composites: int
    capping_percentiles: dict[str, float]


@dataclass(frozen=True)
class VariogramRequest:
    """Everything a fitter needs for one domain and element."""

    domain: str
    element: str
    xyz: Array
    values: Array
    params: VariographyParams


@dataclass(frozen=True)
class FittedVariogram:
    """A fitted model with the experimental variograms and the goodness of fit."""

    model: VariogramModel
    experimental: tuple[ExperimentalVariogram, ...]
    n_samples: int
    sample_variance: float
    borrowed_from: str | None = None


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
    """Errors of each method against the true field at block centres."""

    domain: str
    element: str
    metrics: dict[str, ErrorMetrics]  # method -> metrics


@dataclass(frozen=True)
class ValidationResult:
    """AC9 evidence."""

    mean_checks: tuple[MeanCheck, ...]
    truth: tuple[TruthComparison, ...]
    swaths: dict[tuple[str, str, str], SwathProfile]  # (domain, element, axis) -> profile
    truth_offset_max_m: float
    ok_beats_nn: dict[str, bool]
    truth_values: dict[str, Array] = field(default_factory=dict)  # block-aligned true grades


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
