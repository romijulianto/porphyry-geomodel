"""Use case: build the 3D geological model from the curated drillholes and validate it (AC7)."""

from dataclasses import dataclass, field, replace

import numpy as np

from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.geomodel_ports import (
    GeologicalModel,
    ModelAuditor,
    ModelReportStore,
    StructuralModeller,
    TrueGeologySource,
)
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.application.settings import CompositeSettings
from porphyry_geomodel.domain.compositing import composite_hole
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.drillhole import Drillhole
from porphyry_geomodel.domain.fault_interpretation import (
    BrokenRun,
    FaultCriteria,
    FaultInterpretation,
    broken_runs,
    fault_variants,
    interpret_fault,
)
from porphyry_geomodel.domain.structural import (
    AIR,
    LITHOLOGY_CODES,
    WEATHERING_CODES,
    FaultSurface,
    StructuralInputs,
    StructuralParams,
    build_structural_inputs,
    modelled_lithology,
    pick_contacts,
)
from porphyry_geomodel.domain.topography import Terrain, TopographyGrid

Located = list[tuple[str, np.ndarray, str, str, float]]


@dataclass(frozen=True)
class Agreement:
    """Agreement between predicted and logged codes at composite locations."""

    n: int
    fraction: float
    per_unit: dict[str, float]
    confusion: dict[str, dict[str, int]]


@dataclass(frozen=True)
class ModelValidation:
    """Everything the validation of the model reports."""

    lithology: Agreement
    weathering: Agreement
    holdout: Agreement | None
    n_holes: int
    n_holdout_holes: int
    n_contacts: dict[str, int]
    audit: dict[str, float] = field(default_factory=dict)
    # The same checks restated against the true geology (synthetic data only): logs carry
    # logging errors near contacts, so agreement with the logs is not agreement with the truth.
    lithology_vs_truth: Agreement | None = None
    weathering_vs_truth: Agreement | None = None
    holdout_vs_truth: Agreement | None = None
    log_vs_truth: dict[str, float] = field(default_factory=dict)
    fault: dict[str, object] = field(default_factory=dict)  # where the model's fault came from
    #: collar RL minus the DTM under the collar (spec 005 AC84): the collars check the DTM, they
    #: no longer draw the ground; empty when the model has no DTM
    collar_vs_dtm: dict[str, float] = field(default_factory=dict)
    topography: str = ""  # where the ground surface came from


@dataclass(frozen=True)
class FaultPlan:
    """How the model gets its fault (spec 004 AC73). The generator's plane is never an input.

    ``method``:

    - ``derived``: interpreted from the data (broken core in fresh rock and the offset host
      contact, :mod:`porphyry_geomodel.domain.fault_interpretation`); when the interpretation is
      rejected, ``fallback`` is used if one is stated, otherwise no fault;
    - ``plane``: ``plane``, a plane stated by the geologist (``note`` says how it was made, for
      example deliberately perturbed);
    - ``none``: no fault.
    """

    method: str = "derived"
    criteria: FaultCriteria = field(default_factory=FaultCriteria)
    plane: FaultSurface | None = None
    fallback: FaultSurface | None = None
    note: str = ""


@dataclass(frozen=True)
class FaultReport:
    """The fault the model used, where it came from and the interpretation behind it."""

    method: str
    source: str
    surface: FaultSurface | None
    interpretation: FaultInterpretation | None = None
    note: str = ""

    def summary(self) -> dict[str, object]:
        """Flat record for the model report."""
        out: dict[str, object] = {"method": self.method, "source": self.source}
        if self.note:
            out["note"] = self.note
        if self.surface is not None:
            n = np.array(self.surface.normal)
            out.update(
                point=list(self.surface.point),
                dip_deg=float(np.degrees(np.arccos(np.clip(n[2], -1.0, 1.0)))),
                dip_azimuth_deg=float(np.degrees(np.arctan2(n[0], n[1])) % 360.0),
                throw_m=self.surface.throw_m,
            )
        i = self.interpretation
        if i is not None:
            out.update(
                reason=i.reason, accepted=i.accepted, broken_runs=i.n_runs,
                broken_runs_used=i.n_runs_used, holes=i.n_holes, plane_rms_m=i.rms_m,
                throw_se_m=i.throw_se_m, host_picks_hanging=i.n_picks_hanging,
                host_picks_foot=i.n_picks_foot,
            )  # fmt: skip
        return out


@dataclass(frozen=True)
class FaultSensitivityRow:
    """Agreement of the model built with one fault variant (spec 004 AC73)."""

    variant: str
    surface: FaultSurface | None
    lithology_vs_logs: float
    lithology_vs_truth: float
    audit: dict[str, float]


@dataclass(frozen=True)
class GeologicalModelResult:
    """The fitted model, its inputs and its validation."""

    model: GeologicalModel
    inputs: StructuralInputs
    validation: ModelValidation
    holes: tuple[Drillhole, ...]
    fault: FaultReport | None = None


def interpret_fault_from_logs(
    db: DrillholeDatabase,
    holes: list[Drillhole],
    traces: dict[str, DesurveyedTrace],
    criteria: FaultCriteria,
    min_run_m: float,
) -> FaultInterpretation:
    """The fault read from the core runs and the host contact picks of ``holes`` only."""
    ids = {h.collar.hole_id for h in holes} & set(traces)
    selected = (r for r in db.core_runs if r.hole_id in ids)
    runs = []
    for h, f, t in broken_runs(selected, db.lithologies, criteria):
        x, y, z = (float(v) for v in traces[h].positions_at([0.5 * (f + t)])[0])
        runs.append(BrokenRun(h, f, t, (x, y, z)))
    picks = [
        c.xyz
        for h in holes
        if h.collar.hole_id in ids
        for c in pick_contacts(h, traces[h.collar.hole_id], "lithology", min_run_m)
        if {c.above, c.below} == {"VCL", "AND"}
    ]
    return interpret_fault(runs, np.array(picks, dtype=float).reshape(-1, 3), criteria)


def collar_check(collars: np.ndarray, dtm: TopographyGrid | None) -> dict[str, float]:
    """Collar RL minus the DTM at each collar: count, mean, RMS and largest absolute difference."""
    if dtm is None or not len(collars):
        return {}
    diff = collars[:, 2] - dtm(collars[:, :2])
    return {
        "n": float(len(diff)),
        "mean_m": float(diff.mean()),
        "rms_m": float(np.sqrt(np.mean(diff**2))),
        "max_abs_m": float(np.abs(diff).max()),
    }


def holdout_split(hole_ids: list[str], every: int) -> tuple[list[str], list[str]]:
    """Deterministic split: every ``every``-th hole (sorted by id) is held out; ``0`` disables."""
    if every <= 0:
        return list(hole_ids), []
    ordered = sorted(hole_ids)
    held = ordered[every - 1 :: every]
    return [h for h in ordered if h not in held], held


def build_inputs(
    holes: list[Drillhole], traces: dict[str, DesurveyedTrace], params: StructuralParams
) -> StructuralInputs:
    """Structural inputs from the contacts of the given holes."""
    lith, weath = [], []
    for h in holes:
        t = traces[h.collar.hole_id]
        lith += pick_contacts(h, t, "lithology", params.min_run_m)
        weath += pick_contacts(h, t, "weathering", params.min_run_m)
    collars = np.array([[h.collar.x, h.collar.y, h.collar.z] for h in holes], dtype=float)
    stations = np.vstack(
        [
            traces[h.collar.hole_id].positions_at(
                [*np.arange(0.0, h.collar.max_depth, 10.0).tolist(), h.collar.max_depth]
            )
            for h in holes
        ]
    )
    return build_structural_inputs(lith, weath, collars, stations, params)


def _located_composites(
    holes: list[Drillhole], traces: dict[str, DesurveyedTrace], settings: CompositeSettings
) -> Located:
    """Composite midpoints with their logged lithology (as modelled), weathering and depth."""
    out: Located = []
    for h in holes:
        comps = composite_hole(h, settings.compositing, settings.detection_limits)
        mids = np.array([0.5 * (c.from_m + c.to_m) for c in comps])
        if not len(mids):
            continue
        xyz = traces[h.collar.hole_id].positions_at(mids)
        for c, p, depth in zip(comps, xyz, mids, strict=True):
            lith, _, weath = c.domain.partition("-")
            lith = modelled_lithology(lith)
            if lith in LITHOLOGY_CODES and weath in WEATHERING_CODES:
                out.append((c.hole_id, p, lith, weath, float(depth)))
    return out


def _truth_codes(
    located: Located, truth: TrueGeologySource
) -> tuple[Located, list[str], list[str]]:
    """True lithology (as modelled) and weathering at the located composites."""
    keep: Located = []
    lith: list[str] = []
    weath: list[str] = []
    for hole_id in sorted({x[0] for x in located}):
        rows = [x for x in located if x[0] == hole_id]
        codes = truth.codes_at(hole_id, [x[4] for x in rows])
        if codes is None:
            continue
        keep += rows
        lith += [modelled_lithology(c) for c in codes[0]]
        weath += codes[1]
    return keep, lith, weath


def _agreement(predicted: np.ndarray, logged: list[str], codes: tuple[str, ...]) -> Agreement:
    names = np.array((*codes, "AIR"))
    pred = names[np.where(predicted == AIR, len(codes), predicted)]
    truth = np.array(logged)
    hits = pred == truth
    per_unit = {c: float(hits[truth == c].mean()) for c in codes if (truth == c).any()}
    confusion: dict[str, dict[str, int]] = {}
    for logged_code, predicted_code in zip(truth, pred, strict=True):
        row = confusion.setdefault(str(logged_code), {})
        row[str(predicted_code)] = row.get(str(predicted_code), 0) + 1
    return Agreement(
        n=len(truth),
        fraction=float(hits.mean()) if len(truth) else float("nan"),
        per_unit=per_unit,
        confusion=confusion,
    )


class BuildGeologicalModel:
    """Contacts and orientations from the logs, a GemPy model, and its validation."""

    def __init__(
        self,
        repository: DrillholeRepository,
        modeller: StructuralModeller,
        composite: CompositeSettings,
        structural: StructuralParams | None = None,
        store: ModelReportStore | None = None,
        auditor: ModelAuditor | None = None,
        holdout_every: int = 5,
        truth: TrueGeologySource | None = None,
        fault: FaultPlan | None = None,
        terrain: Terrain | None = None,
        dtm_spacing_m: float = 10.0,
    ) -> None:
        """Wire the curated repository, the modeller and the optional store and auditor.

        ``fault`` decides the model's fault (spec 004 AC73); without it the fault of
        ``structural`` is used as it is. ``terrain`` is the project DTM: every model built here
        takes its ground surface from it, sampled every ``dtm_spacing_m`` over the model extent
        (spec 005 AC84); without it the modeller interpolates the collar elevations.
        """
        self._repository = repository
        self._modeller = modeller
        self._composite = composite
        self._structural = structural or StructuralParams()
        self._store = store
        self._auditor = auditor
        self._holdout_every = holdout_every
        self._truth = truth
        self._fault = fault
        self._terrain = terrain
        self._dtm_spacing = dtm_spacing_m

    @property
    def topography_source(self) -> str:
        """Where the ground surface of the model comes from, in words for the report."""
        if self._terrain is None:
            return "interpolated from the collar elevations (no DTM given)"
        return f"project DTM, sampled every {self._dtm_spacing:g} m over the model extent"

    def _inputs(
        self,
        holes: list[Drillhole],
        traces: dict[str, DesurveyedTrace],
        params: StructuralParams,
    ) -> StructuralInputs:
        """Structural inputs of ``holes``, with the DTM over their extent when there is one."""
        inputs = build_inputs(holes, traces, params)
        if self._terrain is None:
            return inputs
        grid = TopographyGrid.sample(self._terrain, inputs.extent[:4], self._dtm_spacing)
        return replace(inputs, topography=grid)

    def _resolve_fault(
        self, db: DrillholeDatabase, holes: list[Drillhole], traces: dict[str, DesurveyedTrace]
    ) -> FaultReport | None:
        """The fault the model uses, from the plan (``None``: keep the structural parameters')."""
        plan = self._fault
        if plan is None:
            return None
        if plan.method == "none":
            return FaultReport("none", "none (by configuration)", None, note=plan.note)
        if plan.method == "plane":
            return FaultReport("plane", "given plane", plan.plane, note=plan.note)
        if plan.method != "derived":
            raise ValueError(f"unknown fault method {plan.method!r}")
        found = interpret_fault_from_logs(
            db, holes, traces, plan.criteria, self._structural.min_run_m
        )
        if found.accepted:
            return FaultReport("derived", "interpreted from the data", found.surface, found)
        if plan.fallback is not None:
            return FaultReport(
                "derived", "fallback plane (interpretation rejected)", plan.fallback, found,
                plan.note,
            )  # fmt: skip
        return FaultReport("derived", "none (interpretation rejected, no fallback)", None, found)

    def _params(self, report: FaultReport | None) -> StructuralParams:
        if report is None:
            return self._structural
        return replace(self._structural, fault=report.surface)

    def execute(self, validate: bool = True) -> GeologicalModelResult:
        """Fit the model on all holes; validate at composites and on held-out holes."""
        db = self._repository.load()
        holes, _ = db.build_drillholes()
        traces = DesurveyHoles(self._repository).execute(db).traces
        fault = self._resolve_fault(db, holes, traces)
        params = self._params(fault)
        inputs = self._inputs(holes, traces, params)
        model = self._modeller.build(inputs)
        fault_summary = fault.summary() if fault is not None else {}
        collars = collar_check(inputs.collars, inputs.topography)
        if not validate:
            empty = Agreement(0, float("nan"), {}, {})
            val = ModelValidation(
                empty, empty, None, len(holes), 0, inputs.n_contacts, fault=fault_summary,
                collar_vs_dtm=collars, topography=self.topography_source,
            )  # fmt: skip
            return GeologicalModelResult(model, inputs, val, tuple(holes), fault)
        located = _located_composites(holes, traces, self._composite)
        xyz = np.array([x[1] for x in located])
        lith = _agreement(model.lithology_at(xyz), [x[2] for x in located], LITHOLOGY_CODES)
        vs_truth = self._against_truth(model, located)
        weath = _agreement(model.weathering_at(xyz), [x[3] for x in located], WEATHERING_CODES)
        holdout = None
        holdout_truth: Agreement | None = None
        held_ids: list[str] = []
        if self._holdout_every > 0:
            fit_ids, held_ids = holdout_split(
                [h.collar.hole_id for h in holes], self._holdout_every
            )
            fit = [h for h in holes if h.collar.hole_id in set(fit_ids)]
            held = [h for h in holes if h.collar.hole_id in set(held_ids)]
            # the held-out holes inform neither the contacts nor the fault of the cross-check
            cv_params = self._params(self._resolve_fault(db, fit, traces))
            cv_model = self._modeller.build(self._inputs(fit, traces, cv_params))
            cv_located = _located_composites(held, traces, self._composite)
            if cv_located:
                cv_xyz = np.array([x[1] for x in cv_located])
                holdout = _agreement(
                    cv_model.lithology_at(cv_xyz), [x[2] for x in cv_located], LITHOLOGY_CODES
                )
                holdout_truth = self._against_truth(cv_model, cv_located)[0]
        audit = self._auditor.audit(model, inputs) if self._auditor else {}
        validation = ModelValidation(
            lith,
            weath,
            holdout,
            len(holes),
            len(held_ids),
            inputs.n_contacts,
            audit,
            vs_truth[0],
            vs_truth[1],
            holdout_truth,
            vs_truth[2],
            fault_summary,
            collars,
            self.topography_source,
        )
        if self._store:
            self._store.save(validation, inputs)
        return GeologicalModelResult(model, inputs, validation, tuple(holes), fault)

    def fault_sensitivity(
        self, result: GeologicalModelResult, shifts: tuple[float, float, float]
    ) -> list[FaultSensitivityRow]:
        """Rebuild the model with the fault shifted one parameter at a time, and with none.

        ``shifts`` are the dip (degrees), position along the normal (m) and throw (m). Every
        variant is scored like the model itself: agreement with the logs at the composites,
        with the true geology there, and the truth audit (which also scores the volume near the
        true fault). Without a fault in ``result`` only the run without a fault is scored.
        """
        db = self._repository.load()
        holes = list(result.holes)
        traces = DesurveyHoles(self._repository).execute(db).traces
        located = _located_composites(holes, traces, self._composite)
        xyz = np.array([x[1] for x in located])
        surface = result.inputs.fault
        variants = fault_variants(surface, shifts) if surface is not None else {"no fault": None}
        rows = []
        for name, variant in variants.items():
            inputs = self._inputs(holes, traces, replace(self._structural, fault=variant))
            model = self._modeller.build(inputs)
            logs = _agreement(model.lithology_at(xyz), [x[2] for x in located], LITHOLOGY_CODES)
            truth = self._against_truth(model, located)[0]
            audit = self._auditor.audit(model, inputs) if self._auditor else {}
            rows.append(
                FaultSensitivityRow(
                    name,
                    variant,
                    logs.fraction,
                    truth.fraction if truth is not None else float("nan"),
                    audit,
                )
            )
        return rows

    def _against_truth(
        self, model: GeologicalModel, located: Located
    ) -> tuple[Agreement | None, Agreement | None, dict[str, float]]:
        """Lithology and weathering agreement against the true geology.

        Also reports how far the logs are from it (the share of composites whose logged code
        differs from the true one).
        """
        if self._truth is None or not located:
            return None, None, {}
        kept, true_lith, true_weath = _truth_codes(located, self._truth)
        if not kept:
            return None, None, {}
        xyz = np.array([x[1] for x in kept])
        lith = _agreement(model.lithology_at(xyz), true_lith, LITHOLOGY_CODES)
        weath = _agreement(model.weathering_at(xyz), true_weath, WEATHERING_CODES)
        wrong = {
            "lithology": float(np.mean([x[2] != t for x, t in zip(kept, true_lith, strict=True)])),
            "weathering": float(
                np.mean([x[3] != t for x, t in zip(kept, true_weath, strict=True)])
            ),
        }
        return lith, weath, wrong
