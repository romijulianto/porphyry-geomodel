"""Configuration of the Phase 3 steps: domaining, variography, kriging, validation, resource."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.application.estimation_models import (
    EdaParams,
    ResourceParams,
    SearchRule,
    ValidationParams,
    VariographyParams,
)
from porphyry_geomodel.domain.resource import ClassificationRules, DensityTable, MetalPrices


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EdaSettings(_Model):
    """Declustering cell sizes (capping percentiles come from the ``composite`` section)."""

    decluster_sizes: tuple[float, ...] = (20, 30, 40, 50, 60, 80, 100, 125, 150, 200)
    decluster_z_factor: float = 1.0
    decluster_offsets: int = 16


class VariographySettings(_Model):
    """Experimental variogram and fitting parameters."""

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
    max_sill_ratio: float = 1.2


class SearchSettings(_Model):
    """Search ellipsoid and neighbourhood rules."""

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


class ValidationSettings(_Model):
    """Acceptance thresholds and swath slicing."""

    mean_tolerance: float = 0.05
    swath_width_m: float = 40.0
    min_swath_count: int = 5


class ResourceSettings(_Model):
    """Densities, classification rules, prices and cut-offs."""

    density_weathered: dict[str, float] = Field(
        default_factory=lambda: {"LCH": 2.30, "OXD": 2.40, "SUP": 2.50}
    )
    density_hypogene: dict[str, float] = Field(
        default_factory=lambda: {"AND": 2.70, "VCL": 2.60, "POR": 2.65, "DYK": 2.70}
    )
    indicated_max_distance_m: float = 70.0
    indicated_min_holes: int = 3
    indicated_min_slope: float = 0.5
    inferred_max_distance_m: float = 140.0
    inferred_min_holes: int = 2
    measured_max_distance_m: float = 0.0
    cu_usd_per_t: float = 9000.0
    au_usd_per_oz: float = 2300.0
    cu_recovery: float = 0.88
    au_recovery: float = 0.70
    cutoffs_cu_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    curve_max_cu_pct: float = 1.0
    curve_step_cu_pct: float = 0.05


class EstimationSettings(_Model):
    """All Phase 3 sections; every field has a documented default."""

    eda: EdaSettings = Field(default_factory=EdaSettings)
    variography: VariographySettings = Field(default_factory=VariographySettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    validation: ValidationSettings = Field(default_factory=ValidationSettings)
    resource: ResourceSettings = Field(default_factory=ResourceSettings)
    docs_dir: str | None = None  # curated figures are copied here (for example docs/figures)
    ofr_file: Path = Path("data/external/PorCuTX2008.txt")

    def eda_params(self, cap_cu: float, cap_au: float, cap_min_count: int) -> EdaParams:
        """Domain statistics parameters (capping from the composite configuration)."""
        e = self.eda
        return EdaParams(
            decluster_sizes=e.decluster_sizes,
            decluster_z_factor=e.decluster_z_factor,
            decluster_offsets=e.decluster_offsets,
            cap_cu_percentile=cap_cu,
            cap_au_percentile=cap_au,
            cap_min_count=cap_min_count,
        )

    def variography_params(self, seed: int) -> VariographyParams:
        """Variography parameters."""
        return VariographyParams(**self.variography.model_dump(), seed=seed)

    def search_rule(self) -> SearchRule:
        """Search rule."""
        return SearchRule(**self.search.model_dump())

    def validation_params(self) -> ValidationParams:
        """Validation parameters."""
        return ValidationParams(**self.validation.model_dump())

    def resource_params(self) -> ResourceParams:
        """Resource parameters."""
        r = self.resource
        return ResourceParams(
            rules=ClassificationRules(
                indicated_max_distance_m=r.indicated_max_distance_m,
                indicated_min_holes=r.indicated_min_holes,
                indicated_min_slope=r.indicated_min_slope,
                inferred_max_distance_m=r.inferred_max_distance_m,
                inferred_min_holes=r.inferred_min_holes,
                measured_max_distance_m=r.measured_max_distance_m,
            ),
            density=DensityTable(dict(r.density_weathered), dict(r.density_hypogene)),
            prices=MetalPrices(r.cu_usd_per_t, r.au_usd_per_oz, r.cu_recovery, r.au_recovery),
            cutoffs_cu_pct=r.cutoffs_cu_pct,
            curve_max_cu_pct=r.curve_max_cu_pct,
            curve_step_cu_pct=r.curve_step_cu_pct,
        )
