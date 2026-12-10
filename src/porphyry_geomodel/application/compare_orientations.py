"""Use case: fan orientation against geological orientation (spec 004 AC71, ADR-0022).

For each main domain, the variogram in the orientation the fans found and the variogram in the
geological orientation (the stock's N315 elongation, flat) are both cross-validated by leaving
out one hole at a time and kriging its composites at point support from the other holes, with
the same search rule. The fan orientation is kept only if it cross-validates clearly better;
otherwise both elements of the domain are fitted and estimated in the geological orientation.
Fans whose score barely changes with angle have no clear minimum: the angle they give,
including the plunge, is reported as undetermined.
"""

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    DomainSamples,
    EdaResult,
    EstimationRequest,
    FittedVariogram,
    OrientationCandidate,
    OrientationParams,
    OrientationResult,
    OrientationRow,
    SearchRule,
)
from porphyry_geomodel.application.estimation_ports import GradeEstimator, OrientationWriter
from porphyry_geomodel.application.fit_variograms import GEOLOGY_FALLBACK, FitVariograms
from porphyry_geomodel.domain.estimate_validation import error_metrics

POINT = (0.1, 0.1, 0.1)
Fits = dict[tuple[str, str], FittedVariogram]


class CompareOrientations:
    """Cross-validate both orientations per domain and keep the better one."""

    def __init__(
        self,
        fitting: FitVariograms,
        estimator: GradeEstimator,
        rule: SearchRule,
        params: OrientationParams | None = None,
        writer: OrientationWriter | None = None,
    ) -> None:
        """Wire the variogram fitting, the point estimator, the search and a writer."""
        self._fitting = fitting
        self._estimator = estimator
        self._rule = rule
        self._p = params or OrientationParams()
        self._writer = writer

    def execute(self, eda: EdaResult, fits: Fits) -> tuple[Fits, OrientationResult]:
        """The fits to estimate with (a copy) and the comparison."""
        p = self._p
        out = dict(fits)
        rows = []
        for name in p.domains:
            key = (name, p.element)
            if name not in eda.samples or key not in fits:
                continue
            ds = eda.samples[name]
            fan = fits[key]
            contrasts, weak = _contrasts(fan, p.weak_contrast)
            spans, flat = _spans(fan, p.flat_tolerance, p.flat_span_deg)
            if fan.borrowed_from is not None:
                rows.append(
                    OrientationRow(
                        name,
                        p.element,
                        None,
                        None,
                        "borrowed",
                        f"model borrowed from {fan.borrowed_from}: too few composites to test",
                        contrasts,
                        weak,
                        spans,
                        flat,
                    )
                )
                continue
            geo_fits = self._fitting.refit(ds, p.geological)
            geo = self._candidate("geological", ds, geo_fits[key], p.element)
            m = fan.model
            fan_orientation = (m.azimuth_deg, m.plunge_deg, m.rotation_deg)
            if m.meta.get("orientation_from") == GEOLOGY_FALLBACK or np.allclose(
                fan_orientation, p.geological
            ):
                rows.append(
                    OrientationRow(
                        name,
                        p.element,
                        None,
                        geo,
                        "geological",
                        "no fan orientation passed the fit acceptance: the geological one is used",
                        contrasts,
                        weak,
                        spans,
                        flat,
                    )
                )
                out.update(geo_fits)
                continue
            fan_c = self._candidate("fan", ds, fan, p.element)
            better = fan_c.rmse < (1.0 - p.rmse_tolerance) * geo.rmse
            chosen = "fan" if better else "geological"
            change = 100.0 * (fan_c.rmse / geo.rmse - 1.0) if geo.rmse > 0 else float("nan")
            reason = (
                f"fan RMSE {fan_c.rmse:.4f} against geological {geo.rmse:.4f} ({change:+.1f} %); "
                + (
                    f"the fan is kept: more than {100 * p.rmse_tolerance:g} % better"
                    if better
                    else f"the fan is not {100 * p.rmse_tolerance:g} % better, so the geological "
                    "orientation (the prior) is used"
                )
            )
            rows.append(
                OrientationRow(
                    name, p.element, fan_c, geo, chosen, reason, contrasts, weak, spans, flat
                )
            )
            if not better:
                out.update(geo_fits)
        result = OrientationResult(tuple(rows), p)
        if any(out[k] is not fits[k] for k in fits):
            self._fitting.save(out)  # the variogram files show the models that estimate
        if self._writer is not None:
            self._writer.write(result)
        return out, result

    def _candidate(
        self, label: str, ds: DomainSamples, fit: FittedVariogram, element: str
    ) -> OrientationCandidate:
        """Leave-one-hole-out point kriging of every composite of the domain."""
        xyz = fit.frame.unfold(ds.xyz) if fit.frame is not None else ds.xyz
        values = ds.values[element]
        search = self._rule.params(fit.model)
        estimate = np.full(ds.n, np.nan)
        for hole in np.unique(ds.hole_index):
            own = ds.hole_index == hole
            request = EstimationRequest(
                ds.domain, element, xyz[~own], values[~own], ds.hole_index[~own], xyz[own],
                POINT, search, fit.model, (1, 1, 1),
            )  # fmt: skip
            estimate[own] = self._estimator.estimate(request).estimate
        metrics = error_metrics(estimate, values)
        m = fit.model
        r = m.effective_ranges()
        passed = fit.assessment.passed if fit.assessment is not None else True
        return OrientationCandidate(
            label, (m.azimuth_deg, m.plunge_deg, m.rotation_deg), metrics.n, metrics.bias,
            metrics.rmse, _slope(estimate, values), (float(r[0]), float(r[1]), float(r[2])),
            passed,
        )  # fmt: skip


def _contrasts(
    fit: FittedVariogram, weak_contrast: float
) -> tuple[tuple[tuple[str, float, float], ...], tuple[str, ...]]:
    """(plane, chosen angle, contrast) of each fan and the planes without a clear minimum."""
    out, weak = [], []
    for fan in fit.fans:
        score = np.asarray(fan.score, dtype=float)
        score = score[np.isfinite(score)]
        if score.size == 0 or score.max() <= 0:
            continue
        contrast = float((score.max() - score.min()) / score.max())
        out.append((fan.plane, float(fan.chosen_deg), contrast))
        if contrast < weak_contrast:
            weak.append(fan.plane)
    return tuple(out), tuple(weak)


def near_minimum_span(
    angles: np.ndarray, score: np.ndarray, tolerance: float, period: float = 180.0
) -> tuple[float, float]:
    """Smallest arc (lowest, highest angle) holding every angle within ``tolerance`` of the min.

    Fan angles are line orientations, so they repeat every ``period`` degrees: 165 and 0 are
    neighbours on a horizontal fan. The arc is returned with ``lowest`` in ``[0, period)`` and
    ``highest = lowest + span``.
    """
    a = np.asarray(angles, dtype=float)
    v = np.asarray(score, dtype=float)
    ok = np.isfinite(v)
    a, v = a[ok], v[ok]
    if a.size == 0:
        return float("nan"), float("nan")
    near = np.sort(np.unique(np.mod(a[v <= v.min() * (1.0 + tolerance)], period)))
    if near.size == 1:
        return float(near[0]), float(near[0])
    gaps = np.diff(np.r_[near, near[0] + period])  # the last gap wraps around
    k = int(np.argmax(gaps))
    lowest = float(near[(k + 1) % near.size])
    return lowest, lowest + period - float(gaps[k])


def _spans(
    fit: FittedVariogram, tolerance: float, flat_span_deg: float
) -> tuple[tuple[tuple[str, float, float], ...], tuple[str, ...]]:
    """(plane, lowest, highest near-minimum angle) of each fan and the flat-bottomed planes."""
    out, flat = [], []
    for fan in fit.fans:
        lo, hi = near_minimum_span(np.asarray(fan.angles_deg), np.asarray(fan.score), tolerance)
        if not np.isfinite(lo):
            continue
        out.append((fan.plane, lo, hi))
        if hi - lo >= flat_span_deg:
            flat.append(fan.plane)
    return tuple(out), tuple(flat)


def _slope(estimate: np.ndarray, truth: np.ndarray) -> float:
    ok = np.isfinite(estimate) & np.isfinite(truth)
    if ok.sum() < 3 or np.var(estimate[ok]) == 0:
        return float("nan")
    return float(np.cov(estimate[ok], truth[ok])[0, 1] / np.var(estimate[ok], ddof=1))
