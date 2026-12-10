"""Length-weighted compositing to a fixed length with domain breaks and residual handling.

Samples are first split at the logged lithology/weathering contacts, so that no composite
crosses a logged contact; each piece keeps the grade of the whole sample (an assay cannot be
divided). Runs of contiguous pieces inside one logged domain are then cut into composites of
``length_m`` starting at the contact, so below a contact logged inside a sample the composite
edges no longer fall on sample edges. Every composite grade is the length-weighted mean of the
sample metres that carry a grade, so metal (grade x length) is conserved exactly.
"""

import itertools
from bisect import bisect_right
from dataclasses import dataclass
from typing import Literal

from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.drillhole import Drillhole
from porphyry_geomodel.domain.grades import DetectionLimits, effective_grade

_EPS = 1e-9
UNLOGGED = "UNLOGGED"


@dataclass(frozen=True)
class CompositingParams:
    """Compositing rules.

    Attributes:
        length_m: Target composite length.
        min_residual_fraction: A residual shorter than this fraction of ``length_m`` is merged
            into the previous composite of the same run (``residual="merge"``).
        min_coverage_fraction: Minimum share of a composite that must carry a grade for the
            composite to receive one; otherwise its grade is ``None``.
        residual: ``"merge"`` merges small residuals; ``"keep"`` always keeps them as their own
            (shorter) composite.
    """

    length_m: float = 4.0
    min_residual_fraction: float = 0.5
    min_coverage_fraction: float = 0.5
    residual: Literal["merge", "keep"] = "merge"


@dataclass(frozen=True)
class _Piece:
    from_m: float
    to_m: float
    domain: str
    cu: float | None
    au: float | None


def _split_samples(hole: Drillhole, limits: DetectionLimits) -> list[_Piece]:
    lith = hole.lithologies
    starts = [x.from_m for x in lith]
    contacts = sorted({b for x in lith for b in (x.from_m, x.to_m)})
    pieces: list[_Piece] = []
    for a in hole.assays:
        cu = effective_grade(a.cu_pct, a.cu_flag, limits.cu_pct)
        au = effective_grade(a.au_ppm, a.au_flag, limits.au_ppm)
        cuts = [a.from_m, *[c for c in contacts if a.from_m + _EPS < c < a.to_m - _EPS], a.to_m]
        for f, t in itertools.pairwise(cuts):
            mid = 0.5 * (f + t)
            k = bisect_right(starts, mid) - 1
            domain = UNLOGGED
            if k >= 0 and lith[k].from_m - _EPS <= mid <= lith[k].to_m + _EPS:
                domain = lith[k].domain_code
            pieces.append(_Piece(f, t, domain, cu, au))
    return pieces


def _runs(pieces: list[_Piece]) -> list[list[_Piece]]:
    runs: list[list[_Piece]] = []
    for p in pieces:
        if runs and abs(runs[-1][-1].to_m - p.from_m) < _EPS and runs[-1][-1].domain == p.domain:
            runs[-1].append(p)
        else:
            runs.append([p])
    return runs


def _edges(start: float, end: float, params: CompositingParams) -> list[float]:
    total = end - start
    n_full = int(total / params.length_m + _EPS)
    edges = [start + k * params.length_m for k in range(n_full + 1)]
    residual = end - edges[-1]
    if residual > _EPS:
        small = residual < params.min_residual_fraction * params.length_m
        if params.residual == "merge" and small and n_full >= 1:
            edges[-1] = end
        else:
            edges.append(end)
    else:
        edges[-1] = end
    return edges


def _weighted(
    run: list[_Piece], lo: float, hi: float, attr: Literal["cu", "au"]
) -> tuple[float, float]:
    metal = 0.0
    length = 0.0
    for p in run:
        overlap = min(p.to_m, hi) - max(p.from_m, lo)
        value = p.cu if attr == "cu" else p.au
        if overlap > 0.0 and value is not None:
            metal += value * overlap
            length += overlap
    return metal, length


def composite_hole(
    hole: Drillhole, params: CompositingParams, limits: DetectionLimits
) -> list[Composite]:
    """Composite one validated drillhole. See the module docstring for the rules."""
    if params.length_m <= 0.0:
        raise ValueError("composite length must be positive")
    out: list[Composite] = []
    for run in _runs(_split_samples(hole, limits)):
        edges = _edges(run[0].from_m, run[-1].to_m, params)
        for lo, hi in itertools.pairwise(edges):
            grades: dict[str, tuple[float | None, float]] = {}
            for attr in ("cu", "au"):
                metal, length = _weighted(run, lo, hi, attr)
                covered = length / (hi - lo) >= params.min_coverage_fraction
                grades[attr] = (metal / length if length > 0 and covered else None, length)
            out.append(
                Composite(
                    hole_id=hole.collar.hole_id,
                    from_m=lo,
                    to_m=hi,
                    domain=run[0].domain,
                    cu_pct=grades["cu"][0],
                    au_ppm=grades["au"][0],
                    cu_length=grades["cu"][1] if grades["cu"][0] is not None else 0.0,
                    au_length=grades["au"][1] if grades["au"][0] is not None else 0.0,
                )
            )
    return out
