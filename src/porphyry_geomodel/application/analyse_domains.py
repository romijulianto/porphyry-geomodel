"""Use case: estimation domains, per-domain capping, declustering and exploratory statistics."""

from dataclasses import replace

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    DomainEda,
    DomainSamples,
    EdaParams,
    EdaResult,
)
from porphyry_geomodel.application.estimation_ports import CompositeLoader, EdaWriter
from porphyry_geomodel.domain.capping import cap_composites
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.declustering import DeclusterResult, decluster
from porphyry_geomodel.domain.estimation_domains import (
    ESTIMATION_DOMAINS,
    WASTE,
    composite_estimation_domain,
)
from porphyry_geomodel.domain.statistics import summarise, weighted_correlation


class AnalyseDomains:
    """Group composites into estimation domains, cap per domain, decluster, summarise."""

    def __init__(
        self,
        loader: CompositeLoader,
        params: EdaParams | None = None,
        writer: EdaWriter | None = None,
    ) -> None:
        """Wire the composite source, the parameters and an optional writer."""
        self._loader = loader
        self._params = params or EdaParams()
        self._writer = writer

    def execute(self) -> EdaResult:
        """Return the samples and statistics of every estimation domain with composites."""
        p = self._params
        composites = [
            replace(c, domain=composite_estimation_domain(c.domain))
            for c in self._loader.load()
            if c.cu_pct is not None and c.au_ppm is not None
        ]
        capped, thresholds = cap_composites(
            composites, p.cap_cu_percentile, p.cap_au_percentile, p.cap_min_count
        )
        samples: dict[str, DomainSamples] = {}
        domains: dict[str, DomainEda] = {}
        for name in ESTIMATION_DOMAINS:
            members = [c for c in capped if c.domain == name]
            if not members:
                continue
            cap = {"cu": thresholds[name].cu, "au": thresholds[name].au}
            samples[name], domains[name] = _analyse(name, members, cap, p)
        result = EdaResult(
            domains,
            samples,
            sum(1 for c in capped if c.domain == WASTE),
            {"cu": p.cap_cu_percentile, "au": p.cap_au_percentile},
        )
        if self._writer is not None:
            self._writer.write(result)
        return result


def _analyse(
    name: str, members: list[Composite], cap: dict[str, float], p: EdaParams
) -> tuple[DomainSamples, DomainEda]:
    hole_ids = tuple(sorted({c.hole_id for c in members}))
    lookup = {h: i for i, h in enumerate(hole_ids)}
    xyz = np.array([[c.x, c.y, c.z] for c in members])
    values = {
        "cu": np.array([c.cu_capped_pct for c in members], dtype=float),
        "au": np.array([c.au_capped_ppm for c in members], dtype=float),
    }
    raw = {
        "cu": np.array([c.cu_pct for c in members], dtype=float),
        "au": np.array([c.au_ppm for c in members], dtype=float),
    }
    clusters: dict[str, DeclusterResult] = {
        e: decluster(xyz, values[e], p.decluster_sizes, p.decluster_z_factor, p.decluster_offsets)
        for e in ELEMENTS
    }
    samples = DomainSamples(
        name,
        xyz,
        np.array([lookup[c.hole_id] for c in members], dtype=np.int64),
        hole_ids,
        values,
        raw,
        {e: clusters[e].weights for e in ELEMENTS},
    )
    eda = DomainEda(
        domain=name,
        n=len(members),
        n_holes=len(hole_ids),
        cap=cap,
        raw={e: summarise(raw[e]) for e in ELEMENTS},
        capped={e: summarise(values[e]) for e in ELEMENTS},
        declustered={e: summarise(values[e], clusters[e].weights) for e in ELEMENTS},
        decluster=clusters,
        correlation=weighted_correlation(values["cu"], values["au"], clusters["cu"].weights),
    )
    return samples, eda
