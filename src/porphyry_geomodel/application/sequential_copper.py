"""Sequential copper samples located in space and coded by estimation domain (spec 004 AC72)."""

import numpy as np

from porphyry_geomodel.application.estimation_models import SequentialCuSamples
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.drillhole import LithologyInterval
from porphyry_geomodel.domain.estimation_domains import estimation_domain


def locate_sequential_copper(
    db: DrillholeDatabase, traces: dict[str, DesurveyedTrace]
) -> SequentialCuSamples:
    """CuAS/CuT and CuCN/CuT of each sequential copper sample, at its midpoint, by domain.

    A sample whose assay interval, trace or logged unit is unknown is skipped, and so is one
    without total copper (no ratio).
    """
    intervals = {a.sample_id: a for a in db.assays}
    logs: dict[str, list[LithologyInterval]] = {}
    for interval in db.lithologies:
        logs.setdefault(interval.hole_id, []).append(interval)
    xyz, domain, f_as, f_cn = [], [], [], []
    for s in db.sequential_cu:
        a = intervals.get(s.sample_id)
        if a is None or a.hole_id not in traces or s.cu_t_pct <= 0:
            continue
        mid = 0.5 * (a.from_m + a.to_m)
        unit = next((i for i in logs.get(a.hole_id, ()) if i.from_m <= mid < i.to_m), None)
        if unit is None:
            continue
        xyz.append(traces[a.hole_id].positions_at([mid])[0])
        domain.append(estimation_domain(unit.lith_code, unit.weathering))
        f_as.append(s.cu_as_pct / s.cu_t_pct)
        f_cn.append(s.cu_cn_pct / s.cu_t_pct)
    return SequentialCuSamples(
        np.array(xyz, dtype=float).reshape(-1, 3),
        tuple(domain),
        np.clip(np.array(f_as, dtype=float), 0.0, 1.0),
        np.clip(np.array(f_cn, dtype=float), 0.0, 1.0),
    )
