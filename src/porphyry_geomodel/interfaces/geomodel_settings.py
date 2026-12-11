"""Configuration of the Phase 2 steps: curation, structural model, block model, views, exchange."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.application.build_geological_model import FaultPlan
from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.domain.curation import CurationParams
from porphyry_geomodel.domain.fault_interpretation import FaultCriteria, perturbed_fault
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
    """Where the model's fault comes from (spec 004 AC73, ADR-0024).

    The generator's fault plane is never given to the model: the true geology is used only to
    measure the model, never to build it.

    - ``derived`` (default): the fault is interpreted from the data. Core runs of fresh rock with
      recovery below ``max_recovery_pct`` and RQD below ``max_rqd_pct`` are fault rock; a plane is
      fitted through them and the throw is read from the host contact picked on either side
      (``domain.fault_interpretation``). If that interpretation fails its checks (``min_holes``,
      ``max_rms_m``, ``min_picks_per_side``, ``min_throw_m``, ``min_throw_t``), the stated plane
      below is used when one is given, otherwise the model has no fault; the report says which.
    - ``plane``: the stated plane (``point`` in mine grid E, N, RL, ``dip_deg`` toward
      ``dip_azimuth_deg``, the hanging wall dropped by ``throw_m``); with ``perturb`` it is first
      shifted by ``perturbation`` (dip degrees, position along the normal in metres, throw in
      metres) with seeded signs, a deliberately wrong interpretation.
    - ``none``: no fault.

    ``sensitivity`` rebuilds the model with the fault shifted by ``perturbation`` one parameter
    at a time, and without it, and reports the agreement of each (``fault_sensitivity.md``).
    """

    method: Literal["derived", "plane", "none"] = "derived"
    max_recovery_pct: float = 75.0
    max_rqd_pct: float = 30.0
    min_holes: int = 4
    max_rms_m: float = 10.0
    min_picks_per_side: int = 3
    min_throw_m: float = 5.0
    min_throw_t: float = 2.0
    point: tuple[float, float, float] | None = None
    dip_deg: float | None = None
    dip_azimuth_deg: float | None = None
    throw_m: float | None = None
    perturb: bool = False
    perturbation: tuple[float, float, float] = (10.0, 25.0, 15.0)
    perturbation_seed: int = 20261211
    sensitivity: bool = True

    def _plane(self) -> tuple[FaultSurface, str] | None:
        if self.point is None or self.dip_deg is None or self.dip_azimuth_deg is None:
            return None
        throw = self.throw_m or 0.0
        if not self.perturb:
            return FaultSurface.from_dip(self.point, self.dip_deg, self.dip_azimuth_deg, throw), ""
        surface, applied = perturbed_fault(
            self.point, self.dip_deg, self.dip_azimuth_deg, throw, self.perturbation,
            self.perturbation_seed,
        )  # fmt: skip
        note = (
            f"perturbed by {applied[0]:+g} deg of dip, {applied[1]:+g} m along the normal and "
            f"{applied[2]:+g} m of throw (seed {self.perturbation_seed})"
        )
        return surface, note

    def plan(self) -> FaultPlan:
        """The application's fault plan."""
        plane = self._plane()
        surface, note = plane if plane is not None else (None, "")
        criteria = FaultCriteria(
            max_recovery_pct=self.max_recovery_pct,
            max_rqd_pct=self.max_rqd_pct,
            min_holes=self.min_holes,
            max_rms_m=self.max_rms_m,
            min_picks_per_side=self.min_picks_per_side,
            min_throw_m=self.min_throw_m,
            min_throw_t=self.min_throw_t,
        )
        if self.method == "plane" and surface is None:
            raise ValueError("fault method 'plane' needs point, dip_deg and dip_azimuth_deg")
        return FaultPlan(
            method=self.method,
            criteria=criteria,
            plane=surface if self.method == "plane" else None,
            fallback=surface if self.method == "derived" else None,
            note=note,
        )


class ModelSettings(_Model):
    """Structural model: data support, grid field spacing, smoothing, validation."""

    support_radius_m: float = 150.0
    stock_top_margin_m: float = 25.0  # the stock is not drawn above its shallowest contact + this
    field_spacing_m: float = 30.0
    stock_neighbours: int = 6
    pick_min_run_m: float = 4.0  # logged runs thinner than this (log slivers) are not contacts
    padding_m: float = 150.0
    z_padding_m: float = 100.0
    # spec 005 AC84 (ADR-0028): the ground surface of the model is the project DTM, sampled every
    # ``dtm_spacing_m`` over the model extent; "collars" interpolates the collar elevations (the
    # earlier practice, kept for comparison: 24.1 m RMSE against the true ground on the default
    # data). ``topography_smoothing`` applies to the collar interpolation only.
    topography: Literal["dtm", "collars"] = "dtm"
    dtm_spacing_m: float = Field(default=10.0, gt=0.0)
    topography_smoothing: float = 0.5
    depth_smoothing: float = 5.0
    holdout_every: int = 5
    min_agreement: float = 0.9
    audit_points: int = 6000
    # interpreted from the data (broken core and the offset host contact); ``fault: null`` runs
    # the model without one. No plane of the generator is configured anywhere (spec 004 AC73).
    fault: FaultSettings | None = Field(default_factory=FaultSettings)
    # spec 004 AC74: the modelled stock against the true stock (synthetic data only), next to the
    # AC7 agreement gate; ``pgm model`` exits 1 below it. Set just below the measured result so a
    # regression fails; it is not a quality target (methodology Section 5).
    min_stock_f1: float = 0.80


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
