"""Use case: composite assays, locate the composites and cap them."""

from dataclasses import replace

import numpy as np

from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.ports import CompositeStore, DrillholeRepository
from porphyry_geomodel.application.results import CompositeResult
from porphyry_geomodel.application.settings import CompositeSettings
from porphyry_geomodel.domain.capping import cap_composites
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.compositing import composite_hole


class CompositeAssays:
    """Composite every valid hole; holes that fail integrity are skipped and reported."""

    def __init__(
        self,
        repository: DrillholeRepository,
        store: CompositeStore,
        settings: CompositeSettings | None = None,
    ) -> None:
        """Wire the repository, the composite store and the parameters."""
        self._repository = repository
        self._store = store
        self._settings = settings or CompositeSettings()

    def execute(self) -> CompositeResult:
        """Return located, capped composites and persist them."""
        s = self._settings
        database = self._repository.load()
        holes, rejected = database.build_drillholes()
        traces = DesurveyHoles(self._repository).execute(database).traces
        composites: list[Composite] = []
        for hole in holes:
            comps = composite_hole(hole, s.compositing, s.detection_limits)
            trace = traces[hole.collar.hole_id]
            mids = np.array([0.5 * (c.from_m + c.to_m) for c in comps])
            xyz = trace.positions_at(mids)
            composites.extend(
                replace(c, x=float(p[0]), y=float(p[1]), z=float(p[2]))
                for c, p in zip(comps, xyz, strict=True)
            )
        capped, thresholds = cap_composites(
            composites, s.cap_cu_percentile, s.cap_au_percentile, s.cap_min_count
        )
        result = CompositeResult(
            composites=tuple(capped),
            thresholds=thresholds,
            rejected=rejected,
            composite_length_m=s.compositing.length_m,
        )
        self._store.save(result, capped)
        return result
