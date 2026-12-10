"""Use case: split the halo into a proximal and a distal sub-domain (spec 004 AC70).

The distance of every block to the nearest block of the modelled stock comes from a distance
transform of the block grid. Halo composites take the distance of the block that holds them,
so composites and blocks are split by the same rule. The split distance is read from the
profile of halo Cu against that distance (``domain.halo.choose_halo_distance``) unless the
configuration states it. The trend of the grade with distance is reported for the undivided
halo and for each sub-domain: the split is worth making only if it reduces the trend.
"""

import numpy as np

from porphyry_geomodel.application.estimation_models import EdaResult, HaloParams, HaloResult
from porphyry_geomodel.application.estimation_ports import DistanceTransform, HaloWriter
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.halo import (
    DistanceProfile,
    HaloDistance,
    Trend,
    choose_halo_distance,
    distance_profile,
    trend,
)
from porphyry_geomodel.domain.structural import LITHOLOGY_CODES

HALO = "HALO_HYP"


class DefineProximalHalo:
    """Distance to the stock, the proximal-halo distance and the evidence for it."""

    def __init__(
        self,
        transform: DistanceTransform,
        params: HaloParams | None = None,
        writer: HaloWriter | None = None,
    ) -> None:
        """Wire the distance transform, the parameters and an optional writer."""
        self._transform = transform
        self._p = params or HaloParams()
        self._writer = writer

    def execute(self, blocks: BlockModel, eda: EdaResult) -> HaloResult:
        """``eda`` is the analysis before the split (the halo as one domain)."""
        p = self._p
        d = blocks.definition
        stock = (blocks.lithology == LITHOLOGY_CODES.index("POR")).reshape(d.nz, d.ny, d.nx)
        if stock.any():
            dist = self._transform.distance(stock, (d.dz, d.dy, d.dx)).ravel().astype(float)
        else:
            dist = np.full(d.n_blocks, np.inf)
        probe = HaloResult(
            p, 0.0, "", None, distance_profile(np.zeros(0), np.zeros(0), p.bin_m, p.max_m), d,
            dist, np.zeros(d.n_blocks, dtype=bool), (),
        )  # fmt: skip
        if HALO not in eda.samples:
            return self._done(probe, 0.0, "no halo composites: the halo is not split", None)
        ds = eda.samples[HALO]
        comp_dist = probe.distance_at(ds.xyz)
        values = ds.values[p.element]
        profile = distance_profile(comp_dist, values, p.bin_m, p.max_m)
        probe = HaloResult(
            p, 0.0, "", None, profile, d, dist, probe.proximal,
            _trends(comp_dist, values, 0.0, p),
        )  # fmt: skip
        choice: HaloDistance | None = None
        if p.distance_m is not None:
            distance = float(p.distance_m)
            reason = f"proximal halo within {distance:g} m of the stock (set by configuration)"
        else:
            try:
                choice = choose_halo_distance(profile, p.fraction, p.min_count)
            except ValueError as err:
                return self._done(probe, 0.0, f"the halo is not split: {err}", None)
            distance, reason = choice.distance_m, choice.reason
        return self._done(probe, distance, reason, choice, comp_dist, values)

    def _done(
        self,
        base: HaloResult,
        distance: float,
        reason: str,
        choice: HaloDistance | None,
        comp_dist: np.ndarray | None = None,
        values: np.ndarray | None = None,
    ) -> HaloResult:
        p = self._p
        proximal = (base.block_distance <= distance) if distance > 0 else base.proximal
        trends = base.trends
        split: tuple[tuple[str, DistanceProfile], ...] = ()
        if distance > 0 and comp_dist is not None and values is not None:
            trends = _trends(comp_dist, values, distance, p)
            near = comp_dist <= distance
            split = (
                ("proximal", distance_profile(comp_dist[near], values[near], p.bin_m, distance)),
                ("distal", distance_profile(comp_dist[~near], values[~near], p.bin_m, p.max_m)),
            )
        result = HaloResult(
            p, distance, reason, choice, base.profile, base.definition, base.block_distance,
            proximal, trends, split,
        )  # fmt: skip
        if self._writer is not None:
            self._writer.write(result)
        return result


def _trends(
    distance: np.ndarray, values: np.ndarray, split_m: float, p: HaloParams
) -> tuple[tuple[str, Trend], ...]:
    out: list[tuple[str, Trend]] = [
        ("halo (undivided)", trend(distance, values, 0.0, p.max_m, p.bin_m))
    ]
    if split_m > 0:
        out += [
            ("proximal", trend(distance, values, 0.0, split_m + 1e-9, p.bin_m)),
            ("distal", trend(distance, values, split_m + 1e-9, p.max_m, p.bin_m)),
        ]
    return tuple(out)
