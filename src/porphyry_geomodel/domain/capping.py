"""Capping (top-cut) of composite grades at a documented percentile, per domain."""

from dataclasses import dataclass, replace

import numpy as np

from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.grades import apply_cap, cap_threshold

GLOBAL = "*"


@dataclass(frozen=True)
class CapThresholds:
    """Capping thresholds of one domain."""

    cu: float
    au: float
    n: int


def _column(composites: list[Composite], attr: str) -> np.ndarray:
    return np.array(
        [np.nan if getattr(c, attr) is None else getattr(c, attr) for c in composites], dtype=float
    )


def cap_composites(
    composites: list[Composite],
    cu_percentile: float,
    au_percentile: float,
    min_count: int = 30,
) -> tuple[list[Composite], dict[str, CapThresholds]]:
    """Cap Cu and Au at the given percentiles, per domain.

    A domain with fewer than ``min_count`` composites uses the global thresholds instead of a
    noisy local percentile. Raw grades are kept; capped values go to ``cu_capped_pct`` and
    ``au_capped_ppm``. Returns the new composites and the thresholds used (key ``"*"`` is global).
    """
    cu_all, au_all = _column(composites, "cu_pct"), _column(composites, "au_ppm")
    thresholds: dict[str, CapThresholds] = {
        GLOBAL: CapThresholds(
            cap_threshold(cu_all, cu_percentile), cap_threshold(au_all, au_percentile), len(cu_all)
        )
    }
    for domain in sorted({c.domain for c in composites}):
        members = [c for c in composites if c.domain == domain]
        if len(members) >= min_count:
            thresholds[domain] = CapThresholds(
                cap_threshold(_column(members, "cu_pct"), cu_percentile),
                cap_threshold(_column(members, "au_ppm"), au_percentile),
                len(members),
            )
        else:
            g = thresholds[GLOBAL]
            thresholds[domain] = CapThresholds(g.cu, g.au, len(members))
    cu_capped = np.array([thresholds[c.domain].cu for c in composites])
    au_capped = np.array([thresholds[c.domain].au for c in composites])
    cu_new = apply_cap(cu_all, cu_capped)
    au_new = apply_cap(au_all, au_capped)
    result = [
        replace(
            c,
            cu_capped_pct=None if np.isnan(cu) else float(cu),
            au_capped_ppm=None if np.isnan(au) else float(au),
        )
        for c, cu, au in zip(composites, cu_new, au_new, strict=True)
    ]
    return result, thresholds
