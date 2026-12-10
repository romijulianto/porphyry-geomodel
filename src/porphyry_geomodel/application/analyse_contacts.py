"""Use case: grade against distance to the contact of two domains; hard or soft boundary."""

from dataclasses import replace

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ELEMENTS,
    ContactParams,
    ContactResult,
    EdaResult,
)
from porphyry_geomodel.application.estimation_ports import ContactWriter
from porphyry_geomodel.domain.contact import (
    BoundaryChoice,
    choose_boundary,
    contact_distances,
    contact_profile,
)


class AnalyseContacts:
    """Profile the grade across the contact of ``params.pair`` and choose the boundary."""

    def __init__(self, params: ContactParams | None = None, writer: ContactWriter | None = None):
        """Wire the parameters and an optional writer."""
        self._p = params or ContactParams()
        self._writer = writer

    def execute(self, eda: EdaResult) -> ContactResult | None:
        """``None`` if one of the two domains has no composites."""
        p = self._p
        a, b = p.pair
        if a not in eda.samples or b not in eda.samples:
            return None
        sa, sb = eda.samples[a], eda.samples[b]
        holes = sorted(set(sa.hole_ids) | set(sb.hole_ids))
        key = {h: i for i, h in enumerate(holes)}
        ka = np.array([key[sa.hole_ids[i]] for i in sa.hole_index], dtype=np.int64)
        kb = np.array([key[sb.hole_ids[i]] for i in sb.hole_index], dtype=np.int64)
        hole = np.concatenate([ka, kb])
        along = np.concatenate([sa.along_m, sb.along_m])
        side_b = np.concatenate([np.zeros(sa.n, bool), np.ones(sb.n, bool)])
        dist = contact_distances(hole, along, side_b)
        profiles = {
            e: contact_profile(dist, np.concatenate([sa.values[e], sb.values[e]]), p.bin_m, p.max_m)
            for e in ELEMENTS
        }
        choice = choose_boundary(profiles[p.element], p.jump_ratio)
        if p.mode == "hard":
            choice = BoundaryChoice(
                "hard", 0.0, choice.jump, choice.contrast, "hard by configuration"
            )
        elif p.mode == "soft":
            choice = replace(
                choice, kind="soft", distance_m=p.soft_distance_m, reason="soft by configuration"
            )
        result = ContactResult(p, profiles, choice, {a: dist[: sa.n], b: dist[sa.n :]})
        if self._writer is not None:
            self._writer.write(result)
        return result
