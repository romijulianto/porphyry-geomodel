"""Use case: fit a nested anisotropic variogram model per estimation domain and element.

Per domain (ADR-0008): the drilling geometry decides whether the domain is a thin sheet; a
sheet is unfolded against its base (``UnfoldedFrame``) before the fit and the frame travels
with the fit so the estimate uses the same coordinates. The duplicates falling in the domain
give the measurement-error floor of the nugget. Gold is fitted in the orientation found for
copper, so both elements share one search ellipsoid per domain, unless that orientation
fails the acceptance criteria for gold; gold then gets its own fans. A fan orientation is kept
only when the data support a model in it that passes the acceptance criteria: otherwise
(sparse data, where a fan is noise) the geological orientation (``azimuth_deg``, flat) is used.

A domain with too few composites borrows a model (ADR-0017): from the fitted domain of the same
geometry (sheet or body) drilled by the most holes, since the holes, not the composites down a
hole, inform the lateral ranges. A borrowing sheet is unfolded against its own base, and the
donor's nugget and sills are rescaled to the borrower's own variance: the shape of the model is
borrowed, not its sill.
"""

from collections.abc import Callable
from dataclasses import replace

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    DomainSamples,
    DuplicatePairs,
    EdaResult,
    FittedVariogram,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.application.estimation_ports import (
    DuplicateSource,
    VariogramFitter,
    VariogramStore,
)
from porphyry_geomodel.domain.variography import (
    UnfoldedFrame,
    base_points,
    hole_geometry,
    measurement_nugget,
    relative_error_variance,
)

GEOLOGY_FALLBACK = "geology: no fit in a fan orientation passes the acceptance criteria"


class FitVariograms:
    """Fit every domain with enough composites; a small domain borrows a model (ADR-0017)."""

    def __init__(
        self,
        fitter: VariogramFitter,
        params: VariographyParams | None = None,
        store: VariogramStore | None = None,
        duplicates: DuplicateSource | None = None,
    ) -> None:
        """Wire the fitter, the parameters, an optional store and the duplicates."""
        self._fitter = fitter
        self._params = params or VariographyParams()
        self._store = store
        self._duplicates = duplicates

    def execute(self, eda: EdaResult) -> dict[tuple[str, str], FittedVariogram]:
        """Fitted variograms keyed by ``(domain, element)``."""
        p = self._params
        pairs = self._duplicates.load() if self._duplicates is not None else None
        fits: dict[tuple[str, str], FittedVariogram] = {}
        for ds in eda.samples.values():
            if ds.n < p.min_composites:
                continue
            fits.update(self._fit_domain(ds, pairs))
        if fits:
            fitted = sorted({d for d, _ in fits})
            for name, ds in eda.samples.items():
                missing = [e for e in ELEMENTS if (name, e) not in fits]
                if not missing:
                    continue
                thin = self._is_thin(ds)
                donor = _donor(fitted, thin, eda, self._is_thin)
                # a sheet keeps its own geometry only when the donor is a sheet as well
                sheet = thin and self._is_thin(eda.samples[donor])
                frame = self._frame(ds) if sheet and p.unfold_thin else None
                for element in missing:
                    fits[(name, element)] = _borrow(
                        fits[(donor, element)], ds, element, donor, sheet, frame
                    )
        if self._store is not None:
            self._store.save(fits)
        return fits

    def save(self, fits: dict[tuple[str, str], FittedVariogram]) -> None:
        """Write ``fits`` again (after the orientation test chose the models that estimate)."""
        if self._store is not None:
            self._store.save(fits)

    def refit(
        self, ds: DomainSamples, orientation: tuple[float, float, float]
    ) -> dict[tuple[str, str], FittedVariogram]:
        """Both elements of a domain fitted in a given orientation (the orientation test)."""
        pairs = self._duplicates.load() if self._duplicates is not None else None
        return self._fit_domain(ds, pairs, orientation)

    def _fit_domain(
        self,
        ds: DomainSamples,
        pairs: DuplicatePairs | None,
        forced: tuple[float, float, float] | None = None,
    ) -> dict[tuple[str, str], FittedVariogram]:
        p = self._params
        thin = self._is_thin(ds)
        frame: UnfoldedFrame | None = None
        xyz = ds.xyz
        if thin and p.unfold_thin:
            frame = self._frame(ds)
            xyz = frame.unfold(ds.xyz)
        local = _in_domain(pairs, ds) if pairs is not None else None
        out: dict[tuple[str, str], FittedVariogram] = {}
        orientation: tuple[float, float, float] | None = forced
        for element in ELEMENTS:
            values = ds.values[element]
            floor = 0.0
            if local is not None and local.depth_m.size:
                rel = relative_error_variance(local.original[element], local.duplicate[element])
                floor = measurement_nugget(rel, values, p.samples_per_composite)
            request = VariogramRequest(
                ds.domain, element, xyz, values, p, ds.hole_index, ds.along_m, ds.lengths,
                floor, orientation, thin,
            )  # fmt: skip
            first = self._fitter.fit(request)
            fit = first
            if forced is not None:
                meta = {**fit.model.meta, "orientation_from": "geology (orientation test)"}
                fit = replace(fit, model=replace(fit.model, meta=meta))
            elif orientation is not None and not _passed(fit):
                own = self._fitter.fit(replace(request, orientation=None))
                if _passed(own) or _worst(own) < _worst(fit):
                    fit = own
            if forced is None and p.use_fans and not _passed(fit):
                # an orientation comes from the fans only when the data support a model that
                # passes: otherwise the geological orientation steers the model and the search
                prior = (p.azimuth_deg, 0.0, 0.0)
                fit = (
                    first
                    if orientation == prior
                    else self._fitter.fit(replace(request, orientation=prior))
                )
                meta = {**fit.model.meta, "orientation_from": GEOLOGY_FALLBACK}
                fit = replace(fit, model=replace(fit.model, meta=meta))
            fit = replace(fit, frame=frame)
            out[(ds.domain, element)] = fit
            if orientation is None:
                m = fit.model
                orientation = (m.azimuth_deg, m.plunge_deg, m.rotation_deg)
        return out

    def _is_thin(self, ds: DomainSamples) -> bool:
        """A sheet: the median intersected thickness is below ``thin_domain_m`` (not a shell)."""
        if ds.domain in self._params.shells:
            return False
        geometry = hole_geometry(ds.hole_index, ds.along_m, ds.xyz, ds.lengths)
        return geometry.along_hole_p50 < self._params.thin_domain_m

    @staticmethod
    def _frame(ds: DomainSamples) -> UnfoldedFrame:
        """The domain unfolded against its own base."""
        geometry = hole_geometry(ds.hole_index, ds.along_m, ds.xyz, ds.lengths)
        return UnfoldedFrame(*base_points(ds.hole_index, ds.xyz, ds.lengths, geometry.direction))


def _donor(
    fitted: list[str],
    thin: bool,
    eda: EdaResult,
    is_thin: Callable[[DomainSamples], bool],
) -> str:
    """The fitted domain of the same geometry drilled by the most holes (then most composites).

    Without a fitted domain of the same geometry, the domain with the most composites.
    """

    def holes(name: str) -> tuple[int, int]:
        ds = eda.samples[name]
        return int(np.unique(ds.hole_index).size), ds.n

    same = [d for d in fitted if is_thin(eda.samples[d]) == thin]
    if same:
        return max(same, key=holes)
    return max(fitted, key=lambda d: eda.samples[d].n)


def _borrow(
    base: FittedVariogram,
    ds: DomainSamples,
    element: str,
    donor: str,
    sheet: bool,
    frame: UnfoldedFrame | None,
) -> FittedVariogram:
    """The donor's model rescaled to the borrower's variance, in the borrower's frame."""
    values = ds.values[element]
    finite = values[np.isfinite(values)]
    var = float(np.var(finite)) if finite.size > 1 else base.sample_variance
    k = var / base.sample_variance if base.sample_variance > 0 else 1.0
    m = base.model
    meta = {
        **m.meta,
        "borrowed_from": donor,
        "sill_rescaled_by": k,
        "sample_variance": var,
        "n_samples": ds.n,
        "unfolded": frame is not None,
    }
    model = replace(
        m,
        nugget=m.nugget * k,
        structures=tuple(replace(st, sill=st.sill * k) for st in m.structures),
        domain=ds.domain,
        meta=meta,
    )
    return replace(
        base,
        model=model,
        n_samples=ds.n,
        sample_variance=var,
        borrowed_from=donor,
        thin=sheet or base.thin,
        frame=frame,
    )


def _in_domain(pairs: DuplicatePairs, ds: DomainSamples) -> DuplicatePairs:
    """Duplicate pairs whose parent lies within a composite of the domain (same hole)."""
    lookup = {h: i for i, h in enumerate(ds.hole_ids)}
    keep = np.zeros(len(pairs.hole_ids), dtype=bool)
    for k, (hole, depth) in enumerate(zip(pairs.hole_ids, pairs.depth_m, strict=True)):
        index = lookup.get(hole)
        if index is None:
            continue
        sel = ds.hole_index == index
        keep[k] = bool(np.any(np.abs(ds.along_m[sel] - depth) <= 0.5 * ds.lengths[sel]))
    return pairs.select(keep)


def _passed(fit: FittedVariogram) -> bool:
    return fit.assessment is None or fit.assessment.passed


def _worst(fit: FittedVariogram) -> float:
    if fit.assessment is None:
        return 0.0
    finite = [v for v in fit.assessment.misfit if v == v]
    return max(finite) if finite else float("inf")
