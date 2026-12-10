"""Configuration of the Phase 2 steps: curation, structural model, block model, views, exchange."""

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.domain.curation import CurationParams
from porphyry_geomodel.domain.grades import DetectionLimits


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CurationSettings(_Model):
    """Thresholds of the curation rules (detection limits come from the generator config)."""

    elevation_threshold_m: float = 25.0
    elevation_neighbours: int = 10

    def params(self, limits: DetectionLimits) -> CurationParams:
        """Map onto the domain parameter object."""
        return CurationParams(
            detection_limits=limits,
            elevation_threshold_m=self.elevation_threshold_m,
            elevation_neighbours=self.elevation_neighbours,
        )


class ModelSettings(_Model):
    """Structural model: data support, grid field spacing, smoothing, validation."""

    support_radius_m: float = 150.0
    field_spacing_m: float = 30.0
    stock_neighbours: int = 6
    padding_m: float = 150.0
    z_padding_m: float = 100.0
    topography_smoothing: float = 0.5
    depth_smoothing: float = 5.0
    holdout_every: int = 5
    min_agreement: float = 0.9
    audit_points: int = 6000


class BlockSettings(_Model):
    """Parent block size (m) and the spacing of the surface height fields."""

    size: tuple[float, float, float] = (10.0, 10.0, 10.0)
    surface_spacing_m: float = 20.0


class VizSettings(_Model):
    """Views: where curated figures are copied and the Cu colour range."""

    docs_dir: str | None = None  # e.g. "docs/figures": the curated figures are copied there
    cu_max_pct: float = 1.0


class InteropSettings(_Model):
    """Exchange files: contour interval of the imported surface and the surface it uses."""

    contour_interval_m: float = 20.0
    footprint_surface: str = "stock_contact"
    trace_step_m: float = 10.0


class ModellingSettings(_Model):
    """All Phase 2 sections; every field has a documented default."""

    curation: CurationSettings = Field(default_factory=CurationSettings)
    model: ModelSettings = Field(default_factory=ModelSettings)
    block: BlockSettings = Field(default_factory=BlockSettings)
    viz: VizSettings = Field(default_factory=VizSettings)
    interop: InteropSettings = Field(default_factory=InteropSettings)
