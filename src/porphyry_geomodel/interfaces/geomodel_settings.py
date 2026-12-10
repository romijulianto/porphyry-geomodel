"""Configuration of the Phase 2 steps: curation, structural model, block model, views, exchange."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.domain.curation import CurationParams
from porphyry_geomodel.domain.structural import FaultSurface


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CurationSettings(_Model):
    """Thresholds of the curation rules; detection limits and QA/QC limits come from elsewhere.

    ``extract_version`` and ``extract_date`` identify the frozen modelling extract; without a date
    the extract is dated by the latest laboratory report in the data.
    """

    elevation_threshold_m: float = 10.0  # collar RL against the DTM
    extract_version: int = 1
    extract_date: date | None = None

    def params(self, qaqc: QaqcThresholds) -> CurationParams:
        """Map onto the domain parameter object."""
        return CurationParams(
            detection_limits=qaqc.detection_limits,
            elevation_threshold_m=self.elevation_threshold_m,
            failed_batch_policy=qaqc.failed_batch_policy,
            qaqc_limits=qaqc.limits(),
            extract_version=self.extract_version,
            extract_date=self.extract_date,
        )


class FaultSettings(_Model):
    """An interpreted normal fault given to the model as an input (not inferred from the picks).

    A plane through ``point`` (mine grid E, N, RL) dipping ``dip_deg`` toward ``dip_azimuth_deg``;
    the hanging wall (the dip-direction side) dropped by ``throw_m``. Without it the model does not
    know about the fault and the host contact and dyke are fitted across it.
    """

    point: tuple[float, float, float]
    dip_deg: float
    dip_azimuth_deg: float
    throw_m: float

    def surface(self) -> FaultSurface:
        """The domain fault surface."""
        return FaultSurface.from_dip(self.point, self.dip_deg, self.dip_azimuth_deg, self.throw_m)


class ModelSettings(_Model):
    """Structural model: data support, grid field spacing, smoothing, validation."""

    support_radius_m: float = 150.0
    stock_top_margin_m: float = 25.0  # the stock is not drawn above its shallowest contact + this
    field_spacing_m: float = 30.0
    stock_neighbours: int = 6
    pick_min_run_m: float = 4.0  # logged runs thinner than this (log slivers) are not contacts
    padding_m: float = 150.0
    z_padding_m: float = 100.0
    topography_smoothing: float = 0.5
    depth_smoothing: float = 5.0
    holdout_every: int = 5
    min_agreement: float = 0.9
    audit_points: int = 6000
    # the fault of the Bukit Hijau project as interpreted from the logs and the surface mapping;
    # ``fault: null`` runs the model without it (a test pins this plane to the synthetic one)
    fault: FaultSettings | None = FaultSettings(
        point=(10123.74, 20123.74, 1250.0), dip_deg=70.0, dip_azimuth_deg=45.0, throw_m=35.0
    )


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
