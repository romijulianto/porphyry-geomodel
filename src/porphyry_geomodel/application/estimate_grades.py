"""Use case: estimate Cu and Au block grades domain by domain (ordinary kriging, NN, IDW)."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    ContactResult,
    EdaResult,
    EstimationRequest,
    EstimationResult,
    FittedVariogram,
    NeighbourhoodPlan,
    ResourceParams,
    SearchParams,
    SearchRule,
)
from porphyry_geomodel.application.estimation_ports import GradeEstimator
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, WASTE, model_domain_index
from porphyry_geomodel.domain.extrapolation import depth_below_data, nearest_sample_distance
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.resource import (
    UNCLASSIFIED,
    cap_classes,
    classify_blocks,
    first_structure_ranges,
    nearest_distance,
    smooth_classes,
)

Array = NDArray[np.float64]
METHODS = ("ok", "nn", "idw")


def _nan(n: int) -> Array:
    return np.full(n, np.nan)


@dataclass(frozen=True)
class EstimationOutcome:
    """The block model with the grade attributes attached, and the raw estimation arrays."""

    blocks: BlockModel
    result: EstimationResult


class EstimateGrades:
    """Estimate every in-ground block of an estimation domain that has samples in range."""

    def __init__(
        self,
        estimators: dict[str, GradeEstimator],
        rule: SearchRule | None = None,
        resource: ResourceParams | None = None,
        low_confidence_holes: frozenset[str] = frozenset(),
    ) -> None:
        """``estimators`` holds the ``ok``, ``nn`` and ``idw`` adapters.

        ``low_confidence_holes`` are holes whose orientation is the plan, not a survey (curation
        flags them); blocks near them are capped in classification.
        """
        missing = set(METHODS) - set(estimators)
        if missing:
            raise ValueError(f"missing estimators: {sorted(missing)}")
        self._estimators = estimators
        self._rule = rule or SearchRule()
        self._resource = resource or ResourceParams()
        self._low_confidence = low_confidence_holes

    def execute(
        self,
        blocks: BlockModel,
        eda: EdaResult,
        fits: dict[tuple[str, str], FittedVariogram],
        plan: NeighbourhoodPlan | None = None,
        contacts: ContactResult | Sequence[ContactResult] | None = None,
    ) -> EstimationOutcome:
        """Estimate the blocks and return the model with ``extra`` grade columns.

        With a ``plan`` (ADR-0009) every domain is estimated once per parent cell, at parent
        support and with the plan's discretisation and neighbourhood; the sub-blocks of that
        domain inside the parent inherit the estimate, so the volume at contacts stays at
        sub-block resolution. With a soft boundary (``contacts``) a domain also uses the
        composites of its neighbour that lie within the sharing distance of the contact. Thin
        domains are estimated in their unfolded frame (ADR-0008).
        """
        d = blocks.definition
        n = d.n_blocks
        size = plan.parent_size if plan is not None else (d.dx, d.dy, d.dz)
        grid = ParentGrid.of_size(d, size)
        parent_of = grid.parent_index()
        parent_centroids = grid.centroids()
        rule = self._rule
        if plan is not None:
            rule = replace(
                rule,
                min_samples=plan.min_samples,
                max_samples=plan.max_samples,
                discretisation=plan.discretisation,
            )
        domain_index = model_domain_index(blocks)
        contact_list: tuple[ContactResult, ...] = (
            () if contacts is None else (contacts,) if isinstance(contacts, ContactResult)
            else tuple(contacts)
        )  # fmt: skip
        estimates = {m: {e: _nan(n) for e in ELEMENTS} for m in METHODS}
        variance = {e: _nan(n) for e in ELEMENTS}
        slope = {e: _nan(n) for e in ELEMENTS}
        efficiency = {e: _nan(n) for e in ELEMENTS}
        support = {
            "n_samples": _nan(n), "n_holes": _nan(n), "hole_distance": _nan(n),
            "nearest_m": _nan(n), "range_ratio": _nan(n),
        }  # fmt: skip
        rules = self._resource.rules
        searches: dict[tuple[str, str], SearchParams] = {}
        negatives: dict[tuple[str, str], int] = {}
        below = _nan(n)
        all_centroids = d.centroids()
        for name in eda.samples:
            if name == WASTE:
                continue
            subs = np.flatnonzero(domain_index == ALL_DOMAINS.index(name))
            below[subs] = depth_below_data(
                all_centroids[subs], eda.samples[name].xyz, rule.max_distance_m
            )
            parents, inverse = np.unique(parent_of[subs], return_inverse=True)
            centroids = parent_centroids[parents]
            xyz, values, holes = _samples(eda, name, contact_list)
            for element in ELEMENTS:
                fit = fits[(name, element)]
                search = rule.params(fit.model)
                searches[(name, element)] = search
                sample_xyz, cen = xyz, centroids
                if fit.frame is not None:
                    sample_xyz, cen = fit.frame.unfold(xyz), fit.frame.unfold(centroids)
                request = EstimationRequest(
                    domain=name,
                    element=element,
                    sample_xyz=sample_xyz,
                    sample_values=values[element],
                    sample_holes=holes,
                    centroids=cen,
                    block_size=size,
                    search=search,
                    model=fit.model,
                    discretisation=rule.discretisation,
                    idw_power=rule.idw_power,
                )
                ok = self._estimators["ok"].estimate(request)
                got = ~np.isnan(ok.estimate)
                negatives[(name, element)] = ok.n_negative
                # sub-blocks inherit the value of their parent cell
                rows = got[inverse]
                idx, src = subs[rows], inverse[rows]
                estimates["ok"][element][idx] = ok.estimate[src]
                variance[element][idx] = ok.variance[src]
                slope[element][idx] = ok.slope[src]
                if ok.efficiency is not None:
                    efficiency[element][idx] = ok.efficiency[src]
                if element == "cu":
                    support["n_samples"][idx] = ok.n_samples[src]
                    support["n_holes"][idx] = ok.n_holes[src]
                    support["hole_distance"][idx] = ok.hole_distance[src]
                    near, ratio = _nearest(
                        cen, got, sample_xyz, fit, rules.single_structure_fraction
                    )
                    support["nearest_m"][idx] = near[src]
                    support["range_ratio"][idx] = ratio[src]
                estimated_parents = np.flatnonzero(got)
                sub = replace(request, centroids=cen[estimated_parents])
                position = np.full(len(parents), -1)
                position[estimated_parents] = np.arange(estimated_parents.size)
                for method in ("nn", "idw"):
                    out = self._estimators[method].estimate(sub)
                    estimates[method][element][idx] = out.estimate[position[src]]
        limit = self._resource.max_below_data_m
        beyond = np.zeros(n, dtype=bool)
        if limit is not None:
            # grade below the drilling is the bottom-of-hole grade projected downward: stop it
            beyond = np.nan_to_num(below, nan=0.0) > limit
            groups: list[dict[str, Array]] = [
                *estimates.values(), variance, slope, efficiency, support,
            ]  # fmt: skip
            for group in groups:
                for column in group.values():
                    column[beyond] = np.nan
        estimated = ~np.isnan(estimates["ok"]["cu"])
        near_low = self._near_low_confidence(d.centroids(), eda, rules.low_confidence_radius_m)
        unsupported = self._unsupported(all_centroids, domain_index, eda) & estimated
        raw_class = cap_classes(
            classify_blocks(
                np.nan_to_num(support["n_holes"]).astype(np.int64),
                support["range_ratio"],
                support["nearest_m"],
                efficiency["cu"],
                slope["cu"],
                estimated,
                rules,
                near_low,
            ),
            unsupported,
            UNCLASSIFIED,
        )
        # majority filter over three parent cells: classes form contiguous volumes (AC33)
        smoothed = smooth_classes(
            raw_class.reshape(d.nz, d.ny, d.nx),
            radius=max(grid.factor[0], 1) if self._resource.smooth_classes else 0,
            passes=self._resource.smoothing_passes,
        ).ravel()
        # the low-confidence cap (AC50) holds after the smoothing: no vote lifts it
        klass = cap_classes(smoothed, near_low, rules.low_confidence_cap)
        # no vote lifts a block whose stock outline no drilled intercept supports (ADR-0026)
        klass = cap_classes(klass, unsupported, UNCLASSIFIED)
        density = self._resource.density.of_blocks(blocks.lithology, blocks.weathering)
        result = EstimationResult(
            domain_index=domain_index,
            estimates=estimates,
            variance=variance,
            slope=slope,
            n_samples=support["n_samples"],
            n_holes=support["n_holes"],
            hole_distance=support["hole_distance"],
            class_code=klass,
            density=density,
            models=fits,
            searches=searches,
            n_negative=negatives,
            plan=plan,
            raw_class_code=raw_class,
            boundary=contact_list[0].choice if contact_list else None,
            below_data_m=below,
            below_data_limit_m=limit,
            n_beyond_limit=int((beyond & (domain_index >= 0)).sum()),
            support_limit_m=self._resource.support_max_distance_m,
            n_unsupported=int(unsupported.sum()),
            efficiency=efficiency,
            nearest_m=support["nearest_m"],
            range_ratio=support["range_ratio"],
        )
        extra = {
            "cu_ok": estimates["ok"]["cu"],
            "au_ok": estimates["ok"]["au"],
            "cu_kvar": variance["cu"],
            "au_kvar": variance["au"],
            "cu_slope": slope["cu"],
            "au_slope": slope["au"],
            "n_samples": support["n_samples"],
            "n_holes": support["n_holes"],
            "hole_dist_m": support["hole_distance"],
            "class_code": klass,
            "est_domain": np.where(domain_index >= 0, domain_index.astype(float), np.nan),
            "below_data_m": below,
            "cu_ke": efficiency["cu"],
            "nearest_m": support["nearest_m"],
            "range_ratio": support["range_ratio"],
        }
        return EstimationOutcome(replace(blocks, extra={**blocks.extra, **extra}), result)

    def _unsupported(
        self, centroids: Array, domain_index: NDArray[np.int8], eda: EdaResult
    ) -> NDArray[np.bool_]:
        """Blocks of a support domain with no composite of their own domain within the limit."""
        out = np.zeros(len(centroids), dtype=bool)
        limit = self._resource.support_max_distance_m
        if limit is None:
            return out
        for name in self._resource.support_domains:
            if name not in eda.samples:
                continue
            subs = np.flatnonzero(domain_index == ALL_DOMAINS.index(name))
            dist = nearest_sample_distance(centroids[subs], eda.samples[name].xyz)
            out[subs] = dist > limit
        return out

    def _near_low_confidence(
        self, centroids: Array, eda: EdaResult, radius_m: float
    ) -> NDArray[np.bool_]:
        """Blocks with a composite of a low-confidence hole within ``radius_m``."""
        flagged = np.zeros(len(centroids), dtype=bool)
        if not self._low_confidence:
            return flagged
        points = [
            ds.xyz[[ds.hole_ids[i] in self._low_confidence for i in ds.hole_index]]
            for ds in eda.samples.values()
        ]
        stacked = np.vstack([p for p in points if len(p)]) if any(len(p) for p in points) else None
        if stacked is None:
            return flagged
        for start in range(0, len(centroids), 20000):  # chunked: blocks x composites distances
            chunk = centroids[start : start + 20000]
            d2 = ((chunk[:, None, :] - stacked[None, :, :]) ** 2).sum(axis=2)
            flagged[start : start + 20000] = d2.min(axis=1) <= radius_m**2
        return flagged


def _nearest(
    centroids: Array,
    estimated: NDArray[np.bool_],
    samples: Array,
    fit: FittedVariogram,
    single_fraction: float,
) -> tuple[Array, Array]:
    """Distance from each estimated parent to its nearest composite: in metres, and reduced.

    Both are measured in the frame of the estimate (unfolded for a sheet). The reduced distance
    is taken in the metric of the first-structure ellipsoid of the domain's Cu model (spec 005
    AC95): 1 means the nearest composite lies on that ellipsoid.
    """
    near, ratio = _nan(len(centroids)), _nan(len(centroids))
    rows = np.flatnonzero(estimated)
    if rows.size:
        ranges = first_structure_ranges(fit.model, single_fraction)
        near[rows] = nearest_distance(centroids[rows], samples)
        ratio[rows] = nearest_distance(centroids[rows], samples, fit.model.axes(), ranges)
    return near, ratio


def _samples(
    eda: EdaResult, name: str, contacts: Sequence[ContactResult]
) -> tuple[Array, dict[str, Array], NDArray[np.int64]]:
    """Composites of a domain, plus those its soft boundaries share (hole indices made unique)."""
    ds = eda.samples[name]
    xyz, values, hole_index = [ds.xyz], {e: [ds.values[e]] for e in ELEMENTS}, [ds.hole_index]
    holes = {h: i for i, h in enumerate(ds.hole_ids)}
    for contact in contacts:
        shared = contact.shared(name)
        if shared is None or shared[0] not in eda.samples:
            continue
        other_name, keep = shared
        other = eda.samples[other_name]
        for h in other.hole_ids:
            holes.setdefault(h, len(holes))
        xyz.append(other.xyz[keep])
        for e in ELEMENTS:
            values[e].append(other.values[e][keep])
        hole_index.append(
            np.array([holes[other.hole_ids[i]] for i in other.hole_index[keep]], np.int64)
        )
    return (
        np.vstack(xyz),
        {e: np.concatenate(v) for e, v in values.items()},
        np.concatenate(hole_index),
    )
