"""Use case: validate a prospectivity model beyond one headline AUC.

The model is knowledge-driven (expert weights), so the headline AUC is a consistency check, not a
blind test: the surface evidence and the truth come from one synthetic geometry and the contact
layer from the drilling. This use case adds three checks that show how much the number means:

1. Layer ablation: the AUC of each evidence layer alone and of the model without each layer.
2. The success-rate curve: the share of the true footprint captured by the top share of the area.
3. Blocked spatial cross-validation: whole squares are held out (with a buffer around them,
   and the squares of the compact footprint dealt to different folds); the
   expert-weight model is scored on them, and so is a logistic model fitted on the other blocks,
   each with and without the drilling-derived contact layer.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.fuzzy import fuzzy_gamma
from porphyry_geomodel.domain.roc import AucInterval, bootstrap_auc, roc_auc
from porphyry_geomodel.domain.spatial_validation import (
    blocked_folds,
    fit_logistic,
    predict_logistic,
    success_rate_curve,
)

Array = NDArray[np.float64]
BoolArray = NDArray[np.bool_]
CONTACT = "contact"
MATERIAL_AUC = 0.01  # a change in AUC smaller than this is not treated as a contribution


@dataclass(frozen=True)
class ValidationParams:
    """Weights and gamma of the model and the layout of the spatial folds."""

    weights: Mapping[str, float]
    gamma: float
    block_m: float = 250.0
    n_folds: int = 4
    buffer_blocks: int = 1
    seed: int = 20261210
    n_boot: int = 2000  # bootstrap resamples of the AUC interval
    ci_level: float = 0.95


@dataclass(frozen=True)
class FoldResult:
    """One held-out fold: its size and the AUC of each method on it."""

    fold: int
    n_test: int
    n_positive: int
    auc_expert: float
    auc_expert_no_contact: float
    auc_logistic: float
    auc_logistic_no_contact: float


@dataclass(frozen=True)
class SpatialCv:
    """Blocked cross-validation summary; folds without both classes are counted as skipped."""

    block_m: float
    n_folds: int
    buffer_blocks: int
    folds: tuple[FoldResult, ...]
    n_skipped: int

    def values(self, name: str) -> list[float]:
        """The per-fold values of one metric."""
        return [float(getattr(f, name)) for f in self.folds]

    def mean(self, name: str) -> float:
        """Mean over the scored folds."""
        v = self.values(name)
        return float(np.mean(v)) if v else float("nan")

    def sd(self, name: str) -> float:
        """Sample standard deviation over the scored folds (NaN for fewer than two)."""
        v = self.values(name)
        return float(np.std(v, ddof=1)) if len(v) > 1 else float("nan")


@dataclass(frozen=True)
class ValidationReport:
    """Everything the targeting report says about how far the headline AUC can be trusted."""

    auc: float
    auc_without_contact: float
    layer_auc: dict[str, float]
    drop_one_auc: dict[str, float]
    success_area: Array
    success_full: Array
    success_no_contact: Array
    spatial_cv: SpatialCv
    logistic_weights: dict[str, float]
    contact_geochem_correlation: float
    n_evaluated: int
    n_positive: int
    auc_ci: AucInterval
    auc_ci_block: AucInterval
    contact_verdict: str = ""
    extras: dict[str, float] = field(default_factory=dict)

    @property
    def contact_adds_auc(self) -> float:
        """Change in AUC when the contact layer is added to the other layers."""
        return self.auc - self.auc_without_contact

    def capture_at(self, area_fraction: float, *, without_contact: bool = False) -> float:
        """Share of the footprint inside the top ``area_fraction`` of the area."""
        curve = self.success_no_contact if without_contact else self.success_full
        return float(np.interp(area_fraction, self.success_area, curve))


def _verdict(layer_auc: float, adds: float, correlation: float) -> str:
    if abs(adds) < MATERIAL_AUC:
        return (
            f"The drilling-derived contact layer does not contribute to the AUC (change "
            f"{adds:+.3f}; alone it scores {layer_auc:.3f}; correlation with the geochemical "
            f"layer {correlation:+.2f}): the surface layers already rank the footprint."
        )
    direction = "raises" if adds > 0 else "lowers"
    return (
        f"The drilling-derived contact layer {direction} the AUC by {abs(adds):.3f} "
        f"(alone {layer_auc:.3f}; correlation with the geochemical layer {correlation:+.2f})."
    )


def _block_ids(easting: Array, northing: Array, block_m: float) -> NDArray[np.int64]:
    """One integer id per square block of ``block_m`` (the blocks of the spatial folds)."""
    bx = np.floor(easting / block_m).astype(np.int64)
    by = np.floor(northing / block_m).astype(np.int64)
    return bx - bx.min() + (by - by.min()) * (int(bx.max() - bx.min()) + 1)


class ValidateTargeting:
    """Ablation, success-rate curve and blocked spatial cross-validation."""

    def __init__(self, params: ValidationParams) -> None:
        """Keep the model parameters and the fold layout."""
        self._p = params

    def _score(self, layers: Mapping[str, Array], names: list[str]) -> Array:
        return fuzzy_gamma({k: layers[k] for k in names}, self._p.weights, self._p.gamma)

    def execute(
        self,
        memberships: Mapping[str, Array],
        usable: BoolArray,
        easting: Array,
        northing: Array,
        footprint: BoolArray,
        covered: BoolArray,
    ) -> ValidationReport:
        """Validate on the cells that are usable and covered by the truth."""
        ok: BoolArray = usable & covered
        names = list(memberships)
        layers = {k: np.asarray(memberships[k], dtype=float)[ok] for k in names}
        y = np.asarray(footprint, dtype=bool)[ok]
        e, n = np.asarray(easting, dtype=float)[ok], np.asarray(northing, dtype=float)[ok]
        others = [k for k in names if k != CONTACT]
        full = self._score(layers, names)
        blind = self._score(layers, others)
        layer_auc = {k: float(roc_auc(layers[k], y)) for k in names}
        drop_one = {
            k: float(roc_auc(self._score(layers, [m for m in names if m != k]), y)) for k in names
        }
        area, success_full = success_rate_curve(full, y)
        _, success_blind = success_rate_curve(blind, y)
        auc, auc_blind = float(roc_auc(full, y)), float(roc_auc(blind, y))
        corr = float(np.corrcoef(layers[CONTACT], layers["geochem"])[0, 1])
        x_all = np.column_stack([layers[k] for k in names])
        coef = fit_logistic(x_all, y)
        return ValidationReport(
            auc=auc,
            auc_without_contact=auc_blind,
            layer_auc=layer_auc,
            drop_one_auc=drop_one,
            success_area=area,
            success_full=success_full,
            success_no_contact=success_blind,
            spatial_cv=self._spatial_cv(layers, names, others, y, e, n),
            logistic_weights=dict(zip(names, (float(c) for c in coef[1:]), strict=True)),
            contact_geochem_correlation=corr,
            n_evaluated=int(ok.sum()),
            n_positive=int(y.sum()),
            auc_ci=bootstrap_auc(
                full, y, n_boot=self._p.n_boot, seed=self._p.seed, level=self._p.ci_level
            ),
            auc_ci_block=bootstrap_auc(
                full,
                y,
                n_boot=self._p.n_boot,
                seed=self._p.seed,
                level=self._p.ci_level,
                groups=_block_ids(e, n, self._p.block_m),
            ),
            contact_verdict=_verdict(layer_auc[CONTACT], auc - auc_blind, corr),
        )

    def _spatial_cv(
        self,
        layers: Mapping[str, Array],
        names: list[str],
        others: list[str],
        y: BoolArray,
        e: Array,
        n: Array,
    ) -> SpatialCv:
        p = self._p
        x_full = np.column_stack([layers[k] for k in names])
        x_blind = np.column_stack([layers[k] for k in others])
        expert, expert_blind = self._score(layers, names), self._score(layers, others)
        results: list[FoldResult] = []
        skipped = 0
        for i, (train, test) in enumerate(
            blocked_folds(e, n, p.block_m, p.n_folds, p.seed, p.buffer_blocks, spread=y)
        ):
            yt, ytr = y[test], y[train]
            if not yt.any() or yt.all() or not ytr.any() or ytr.all():
                skipped += 1
                continue
            logistic = predict_logistic(fit_logistic(x_full[train], ytr), x_full[test])
            logistic_blind = predict_logistic(fit_logistic(x_blind[train], ytr), x_blind[test])
            results.append(
                FoldResult(
                    fold=i,
                    n_test=len(test),
                    n_positive=int(yt.sum()),
                    auc_expert=float(roc_auc(expert[test], yt)),
                    auc_expert_no_contact=float(roc_auc(expert_blind[test], yt)),
                    auc_logistic=float(roc_auc(logistic, yt)),
                    auc_logistic_no_contact=float(roc_auc(logistic_blind, yt)),
                )
            )
        return SpatialCv(p.block_m, p.n_folds, p.buffer_blocks, tuple(results), skipped)
