"""Measured dry bulk density per estimation domain (synthetic data only).

The core density table (Archimedes on core, wax-coated where porous) replaces the assumed density
of an estimation domain when the domain has enough measurements; otherwise the assumed density
stays and the report says so. A measurement takes the estimation domain of the logged interval
at its midpoint, as a geologist codes a density sample from the log.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.domain.core_records import DensityMeasurement
from porphyry_geomodel.domain.drillhole import LithologyInterval
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, HALO_PROX, estimation_domain

#: Density is a property of the rock: the proximal halo is a grade sub-domain of the halo and
#: takes the halo's density, so it has no row of its own.
DENSITY_DOMAINS = tuple(d for d in ALL_DOMAINS if d != HALO_PROX)


@dataclass(frozen=True)
class DomainDensity:
    """Density measurements of one estimation domain: count, mean, standard deviation (t/m3).

    ``used`` is true when the count reaches the minimum and the mean replaces the assumed density.
    ``mean`` and ``sd`` are ``nan`` without measurements (``sd`` also with a single one).
    """

    domain: str
    n: int
    mean: float
    sd: float
    used: bool


def density_samples_by_domain(
    measurements: Iterable[DensityMeasurement], lithologies: Iterable[LithologyInterval]
) -> list[tuple[str, float]]:
    """``(estimation domain, density)`` per measurement; one outside the log is skipped."""
    logs: dict[str, list[LithologyInterval]] = {}
    for interval in lithologies:
        logs.setdefault(interval.hole_id, []).append(interval)
    out: list[tuple[str, float]] = []
    for m in measurements:
        depth = m.midpoint
        hit = next(
            (i for i in logs.get(m.hole_id, ()) if i.from_m <= depth < i.to_m),
            None,
        )
        if hit is not None:
            out.append((estimation_domain(hit.lith_code, hit.weathering), m.density_t_m3))
    return out


def summarise_densities(
    samples: Sequence[tuple[str, float]],
    min_count: int,
    domains: Sequence[str] = DENSITY_DOMAINS,
) -> tuple[DomainDensity, ...]:
    """Count, mean and standard deviation per domain; the mean is used from ``min_count`` on."""
    if min_count < 2:
        raise ValueError("min_count must be at least 2: a mean needs a spread to be trusted")
    out = []
    for name in domains:
        values = np.array([v for d, v in samples if d == name], dtype=float)
        n = int(values.size)
        mean = float(values.mean()) if n else float("nan")
        sd = float(values.std(ddof=1)) if n > 1 else float("nan")
        out.append(DomainDensity(name, n, mean, sd, n >= min_count))
    return tuple(out)
