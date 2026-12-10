"""Exploration targeting: connected target regions from a prospectivity grid and their ranking."""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class TargetRegion:
    """A contiguous group of high-prospectivity cells."""

    label: int
    n_cells: int
    area_ha: float
    mean_score: float
    max_score: float
    integrated_score: float  # sum(score * cell area) in score-hectares: size and intensity
    centroid_row: float
    centroid_col: float
    evidence_means: Mapping[str, float]


def label_regions(mask: NDArray[np.bool_]) -> NDArray[np.int32]:
    """4-connected component labels (0 = background), numbered in raster order."""
    labels = np.zeros(mask.shape, dtype=np.int32)
    current = 0
    rows, cols = mask.shape
    for r0, c0 in zip(*np.nonzero(mask), strict=True):
        if labels[r0, c0]:
            continue
        current += 1
        labels[r0, c0] = current
        queue = deque([(int(r0), int(c0))])
        while queue:
            r, c = queue.popleft()
            for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= rr < rows and 0 <= cc < cols and mask[rr, cc] and not labels[rr, cc]:
                    labels[rr, cc] = current
                    queue.append((rr, cc))
    return labels


def extract_targets(
    score: Array,
    evidence: Mapping[str, Array],
    cell_m: float,
    threshold: float,
    min_area_ha: float,
    max_targets: int,
) -> tuple[list[TargetRegion], NDArray[np.int32]]:
    """Regions where ``score >= threshold`` ranked by integrated score, largest first.

    Returns the ranked regions (rank = list order + 1) and a label raster in which each kept
    region carries its rank (1 = best), everything else 0.
    """
    mask = np.isfinite(score) & (score >= threshold)
    labels = label_regions(mask)
    cell_ha = cell_m * cell_m / 10_000.0
    regions: list[TargetRegion] = []
    for label in range(1, int(labels.max()) + 1):
        sel = labels == label
        n = int(sel.sum())
        if n * cell_ha < min_area_ha:
            continue
        rr, cc = np.nonzero(sel)
        s = score[sel]
        regions.append(
            TargetRegion(
                label=label,
                n_cells=n,
                area_ha=n * cell_ha,
                mean_score=float(s.mean()),
                max_score=float(s.max()),
                integrated_score=float(s.sum() * cell_ha),
                centroid_row=float(rr.mean()),
                centroid_col=float(cc.mean()),
                evidence_means={k: float(np.nanmean(v[sel])) for k, v in evidence.items()},
            )
        )
    regions.sort(key=lambda t: (-t.integrated_score, t.label))
    regions = regions[:max_targets]
    ranked = np.zeros_like(labels)
    for rank, region in enumerate(regions, start=1):
        ranked[labels == region.label] = rank
    return regions, ranked
