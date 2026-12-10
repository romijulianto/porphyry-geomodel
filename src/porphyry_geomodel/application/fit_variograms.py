"""Use case: fit a nested anisotropic variogram model per estimation domain and element."""

from dataclasses import replace

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    EdaResult,
    FittedVariogram,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.application.estimation_ports import VariogramFitter, VariogramStore


class FitVariograms:
    """Fit every domain with enough composites; a small domain borrows the model of the largest."""

    def __init__(
        self,
        fitter: VariogramFitter,
        params: VariographyParams | None = None,
        store: VariogramStore | None = None,
    ) -> None:
        """Wire the fitter, the parameters and an optional store."""
        self._fitter = fitter
        self._params = params or VariographyParams()
        self._store = store

    def execute(self, eda: EdaResult) -> dict[tuple[str, str], FittedVariogram]:
        """Fitted variograms keyed by ``(domain, element)``."""
        p = self._params
        fits: dict[tuple[str, str], FittedVariogram] = {}
        for name, ds in eda.samples.items():
            if ds.n < p.min_composites:
                continue
            for element in ELEMENTS:
                fits[(name, element)] = self._fitter.fit(
                    VariogramRequest(name, element, ds.xyz, ds.values[element], p)
                )
        if fits:
            donor = max({d for d, _ in fits}, key=lambda d: eda.samples[d].n)
            for name in eda.samples:
                for element in ELEMENTS:
                    if (name, element) in fits:
                        continue
                    base = fits[(donor, element)]
                    fits[(name, element)] = replace(
                        base,
                        model=replace(base.model, domain=name),
                        n_samples=eda.samples[name].n,
                        borrowed_from=donor,
                    )
        if self._store is not None:
            self._store.save(fits)
        return fits
