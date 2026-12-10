"""Use case: knowledge-driven prospectivity and ranked drill targets (UC-4)."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_ports import (
    EvidenceInputs,
    EvidenceSource,
    GeochemPoints,
    GridSpec,
    PointGridder,
    TargetWriter,
    TruthFootprintSource,
)
from porphyry_geomodel.application.validate_targeting import (
    ValidateTargeting,
    ValidationParams,
    ValidationReport,
)
from porphyry_geomodel.domain.fuzzy import fuzzy_gamma, linear_membership
from porphyry_geomodel.domain.plan_geometry import (
    convex_hull,
    distance_to_line,
    signed_distance_to_hull,
)
from porphyry_geomodel.domain.robust_stats import additive_index
from porphyry_geomodel.domain.targeting import TargetRegion, extract_targets

Array = NDArray[np.float64]

#: Only the soil survey is gridded: it is a regular, systematic sampling of one medium. Rock chips
#: are biased outcrop samples with a different support, so they are posted as points instead.
GRIDDED_MEDIUM = "soil"

EVIDENCE_LABELS = {
    "geochem": "Cu-Au-Mo geochemical index",
    "magnetic": "magnetic analytic signal",
    "contact": "proximity to the drilled intrusive contact",
    "structure": "proximity to the dyke trend",
}


@dataclass(frozen=True)
class TargetingParams:
    """Method parameters. Weights and ramps are expert choices, set before looking at the AUC."""

    weights: dict[str, float] = field(
        default_factory=lambda: {
            "geochem": 0.35,
            "magnetic": 0.25,
            "contact": 0.30,
            "structure": 0.10,
        }
    )
    gamma: float = 0.8
    geochem_elements: dict[str, float] = field(
        default_factory=lambda: {"au_ppb": 1.0, "mo_ppm": 1.0, "cu_ppm": 1.0}
    )
    geochem_z_low: float = 0.5
    geochem_z_high: float = 3.0
    magnetic_evidence: str = "analytic_signal"  # or "tmi" (valid only near the magnetic pole)
    mag_low_nt: float = 20.0  # TMI ramp, used only when ``magnetic_evidence == "tmi"``
    mag_high_nt: float = 250.0
    as_low_nt_m: float = 0.3  # analytic-signal ramp (nT/m): membership 0 ...
    as_high_nt_m: float = 1.5  # ... and 1
    contact_zero_m: float = 300.0  # membership falls to 0 this far outside the interpreted contact
    structure_zero_m: float = 400.0
    threshold: float = 0.5
    min_area_ha: float = 1.0
    max_targets: int = 5
    cv_block_m: float = 100.0
    cv_folds: int = 4
    cv_buffer_blocks: int = 0
    cv_seed: int = 20261210
    bootstrap_n: int = 2000


@dataclass(frozen=True)
class RankedTarget:
    """A drill target with its rank and a plain-language rationale."""

    rank: int
    region: TargetRegion
    easting: float
    northing: float
    rationale: str


@dataclass(frozen=True)
class TargetingResult:
    """All products of a targeting run."""

    grid: GridSpec
    params: TargetingParams
    memberships: dict[str, Array]
    prospectivity: Array
    target_labels: NDArray[np.int32]
    targets: tuple[RankedTarget, ...]
    auc: float
    auc_without_contact: float  # same score without the drilling-derived contact layer
    n_footprint_cells: int
    n_evaluated_cells: int
    footprint_area_ha: float
    validation: ValidationReport
    posted_geochem: tuple[GeochemPoints, ...] = ()  # media shown as points, not gridded


class RunTargeting:
    """Build evidence layers, combine them with a fuzzy gamma operator and validate."""

    def __init__(
        self,
        source: EvidenceSource,
        gridder: PointGridder,
        truth: TruthFootprintSource,
        writer: TargetWriter,
        params: TargetingParams | None = None,
    ) -> None:
        """Wire the data source, interpolator, truth (validation only) and writer."""
        self._source = source
        self._gridder = gridder
        self._truth = truth
        self._writer = writer
        self._params = params or TargetingParams()

    def _geochem(self, data: EvidenceInputs) -> Array:
        p = self._params
        soil = [m for m in data.geochem if m.medium == GRIDDED_MEDIUM]
        if not soil:
            raise ValueError(f"the geochemical layer needs the {GRIDDED_MEDIUM!r} survey")
        medium = soil[0]
        return self._gridder.grid(
            data.grid,
            medium.easting,
            medium.northing,
            additive_index(medium.values, p.geochem_elements),
        )

    def _magnetic(self, data: EvidenceInputs) -> Array:
        """Magnetic membership: analytic signal by default (valid at low magnetic latitude).

        The raw total field is only a usable proxy near the pole: at the site it is a dipole
        displaced from its source, so a TMI ramp is available only by explicit choice.
        """
        p = self._params
        if p.magnetic_evidence == "analytic_signal":
            return linear_membership(data.analytic_signal_nt_m, p.as_low_nt_m, p.as_high_nt_m)
        if p.magnetic_evidence == "tmi":
            return linear_membership(data.tmi_nt, p.mag_low_nt, p.mag_high_nt)
        raise ValueError(f"unknown magnetic_evidence {p.magnetic_evidence!r}")

    def execute(self) -> TargetingResult:
        """Run the model, validate it against the true footprint and write the products."""
        p, data = self._params, self._source.load()
        gx, gy = data.grid.centres()
        valid = np.isfinite(data.tmi_nt)
        z_index = self._geochem(data)
        hull = convex_hull(data.intrusive_easting, data.intrusive_northing)
        signed = signed_distance_to_hull(gx, gy, hull)
        x0, y0, az = data.structure
        memberships = {
            "geochem": linear_membership(z_index, p.geochem_z_low, p.geochem_z_high),
            "magnetic": self._magnetic(data),
            "contact": linear_membership(signed, -p.contact_zero_m, 0.0),
            "structure": linear_membership(
                distance_to_line(gx, gy, x0, y0, az), p.structure_zero_m, 0.0
            ),
        }
        for name, m in memberships.items():
            memberships[name] = np.where(valid & np.isfinite(m), m, np.nan)
        usable = valid & np.all([np.isfinite(m) for m in memberships.values()], axis=0)
        filled = {k: np.where(usable, m, 0.5) for k, m in memberships.items()}
        score = np.where(usable, fuzzy_gamma(filled, p.weights, p.gamma), np.nan)
        regions, labels = extract_targets(
            score, memberships, data.grid.cell, p.threshold, p.min_area_ha, p.max_targets
        )
        targets = tuple(self._rank(i, r, data.grid, hull) for i, r in enumerate(regions, 1))
        footprint, covered = self._truth.footprint(data.grid)
        evaluated = usable & covered
        validation = ValidateTargeting(
            ValidationParams(
                p.weights,
                p.gamma,
                p.cv_block_m,
                p.cv_folds,
                p.cv_buffer_blocks,
                p.cv_seed,
                p.bootstrap_n,
            )
        ).execute(filled, usable, gx, gy, footprint, covered)
        auc, auc_blind = validation.auc, validation.auc_without_contact
        cell_ha = data.grid.cell**2 / 10_000.0
        result = TargetingResult(
            grid=data.grid,
            params=p,
            memberships=memberships,
            prospectivity=score,
            target_labels=labels,
            targets=targets,
            auc=auc,
            auc_without_contact=auc_blind,
            n_footprint_cells=int((footprint & evaluated).sum()),
            n_evaluated_cells=int(evaluated.sum()),
            footprint_area_ha=float((footprint & evaluated).sum() * cell_ha),
            validation=validation,
            posted_geochem=tuple(m for m in data.geochem if m.medium != GRIDDED_MEDIUM),
        )
        self._writer.write(result)
        return result

    def _rank(self, rank: int, region: TargetRegion, grid: GridSpec, hull: Array) -> RankedTarget:
        e = grid.west + (region.centroid_col + 0.5) * grid.cell
        n = grid.north - (region.centroid_row + 0.5) * grid.cell
        em = region.evidence_means
        ordered = sorted(em.items(), key=lambda kv: -kv[1] * self._params.weights[kv[0]])
        lead = ", ".join(f"{EVIDENCE_LABELS[k]} ({v:.2f})" for k, v in ordered[:2])
        inside = bool(signed_distance_to_hull(np.array([e]), np.array([n]), hull)[0] >= 0.0)
        position = "inside" if inside else "outside"
        rationale = (
            f"Strongest evidence: {lead}. Mean score {region.mean_score:.2f} over "
            f"{region.area_ha:.1f} ha; centre lies {position} the drilled intrusive outline."
        )
        return RankedTarget(rank, region, e, n, rationale)
