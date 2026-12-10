"""Use case: build the 3D geological model from the curated drillholes and validate it (AC7)."""

from dataclasses import dataclass, field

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
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.drillhole import Drillhole
from porphyry_geomodel.domain.structural import (
    AIR,
    LITHOLOGY_CODES,
    WEATHERING_CODES,
    StructuralInputs,
    StructuralParams,
    build_structural_inputs,
    modelled_lithology,
    pick_contacts,
)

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


@dataclass(frozen=True)
class GeologicalModelResult:
    """The fitted model, its inputs and its validation."""

    model: GeologicalModel
    inputs: StructuralInputs
    validation: ModelValidation
    holes: tuple[Drillhole, ...]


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
    ) -> None:
        """Wire the curated repository, the modeller and the optional store and auditor."""
        self._repository = repository
        self._modeller = modeller
        self._composite = composite
        self._structural = structural or StructuralParams()
        self._store = store
        self._auditor = auditor
        self._holdout_every = holdout_every
        self._truth = truth

    def execute(self, validate: bool = True) -> GeologicalModelResult:
        """Fit the model on all holes; validate at composites and on held-out holes."""
        db = self._repository.load()
        holes, _ = db.build_drillholes()
        traces = DesurveyHoles(self._repository).execute(db).traces
        inputs = build_inputs(holes, traces, self._structural)
        model = self._modeller.build(inputs)
        if not validate:
            empty = Agreement(0, float("nan"), {}, {})
            val = ModelValidation(empty, empty, None, len(holes), 0, inputs.n_contacts)
            return GeologicalModelResult(model, inputs, val, tuple(holes))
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
            cv_model = self._modeller.build(build_inputs(fit, traces, self._structural))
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
        )
        if self._store:
            self._store.save(validation, inputs)
        return GeologicalModelResult(model, inputs, validation, tuple(holes))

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
