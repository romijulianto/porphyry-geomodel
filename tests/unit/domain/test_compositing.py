"""Length-weighted compositing: metal conservation, domain breaks, residuals (AC6)."""

import math

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from porphyry_geomodel.domain.capping import cap_composites
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.compositing import CompositingParams, composite_hole
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Drillhole,
    LithologyInterval,
    SurveyStation,
    ValueFlag,
)
from porphyry_geomodel.domain.grades import DetectionLimits

DL = DetectionLimits()


def _hole(
    cu: list[float | None],
    au: list[float | None] | None = None,
    step: float = 2.0,
    lith: list[tuple[float, float, str]] | None = None,
    cu_flags: list[ValueFlag] | None = None,
) -> Drillhole:
    n = len(cu)
    depth = n * step
    assays = [
        Assay(
            hole_id="H",
            from_m=i * step,
            to_m=(i + 1) * step,
            sample_id=f"S{i}",
            cu_pct=cu[i],
            au_ppm=(au[i] if au else 0.1),
            batch_id="B",
            cu_flag=(cu_flags[i] if cu_flags else ValueFlag.OK),
        )
        for i in range(n)
    ]
    lith = lith or [(0.0, depth, "POR")]
    lithologies = [LithologyInterval("H", f, t, c, "HYP") for f, t, c in lith]
    return Drillhole.create(
        Collar("H", 0, 0, 100, depth), [SurveyStation("H", 0, 0, -60)], assays, lithologies
    )


def _weighted_mean(vals: list[float], lens: list[float]) -> float:
    return float(np.dot(vals, lens) / np.sum(lens))


def test_metal_is_conserved_exactly() -> None:
    cu = [0.1, 0.9, 0.3, 1.2, 0.05, 0.7, 0.4, 0.2, 0.8, 0.6, 0.35]
    hole = _hole(cu)
    comps = composite_hole(hole, CompositingParams(length_m=6.0), DL)
    before = _weighted_mean([a.cu_pct or 0.0 for a in hole.assays], [a.length for a in hole.assays])
    after = _weighted_mean([c.cu_pct or 0.0 for c in comps], [c.cu_length for c in comps])
    assert math.isclose(before, after, abs_tol=1e-9)
    assert math.isclose(sum(c.cu_length for c in comps), 22.0, abs_tol=1e-9)


@settings(max_examples=60, deadline=None)
@given(
    values=st.lists(st.floats(min_value=0.01, max_value=3.0), min_size=3, max_size=60),
    length=st.sampled_from([3.0, 4.0, 5.0, 6.5, 10.0]),
)
def test_conservation_holds_for_any_grades_and_length(values: list[float], length: float) -> None:
    hole = _hole(list(values))
    comps = composite_hole(hole, CompositingParams(length_m=length), DL)
    metal_before = sum(v * 2.0 for v in values)
    metal_after = sum((c.cu_pct or 0.0) * c.cu_length for c in comps)
    assert math.isclose(metal_before, metal_after, rel_tol=1e-12, abs_tol=1e-9)


def test_composites_do_not_cross_domain_breaks_and_split_samples() -> None:
    # Contact at 5 m falls inside the third 2 m sample (4-6): the sample is split.
    hole = _hole([0.2] * 5, lith=[(0.0, 5.0, "AND"), (5.0, 10.0, "POR")])
    comps = composite_hole(hole, CompositingParams(length_m=4.0), DL)
    assert {c.domain for c in comps} == {"AND-HYP", "POR-HYP"}
    for c in comps:
        assert not (c.from_m < 5.0 < c.to_m)
    assert math.isclose(sum(c.to_m - c.from_m for c in comps), 10.0)


def test_small_residual_is_merged_into_previous_composite() -> None:
    comps = composite_hole(_hole([0.5] * 5), CompositingParams(length_m=4.5), DL)  # 10 m
    assert [(c.from_m, c.to_m) for c in comps] == [(0.0, 4.5), (4.5, 10.0)]


def test_large_residual_becomes_its_own_composite() -> None:
    comps = composite_hole(_hole([0.5] * 5), CompositingParams(length_m=6.0), DL)  # 10 = 6 + 4
    assert [(c.from_m, c.to_m) for c in comps] == [(0.0, 6.0), (6.0, 10.0)]


def test_residual_policy_keep_never_merges() -> None:
    params = CompositingParams(length_m=4.5, residual="keep")
    comps = composite_hole(_hole([0.5] * 5), params, DL)
    assert [(c.from_m, c.to_m) for c in comps] == [(0.0, 4.5), (4.5, 9.0), (9.0, 10.0)]


def test_short_run_shorter_than_composite_length_is_kept() -> None:
    comps = composite_hole(_hole([0.5] * 1), CompositingParams(length_m=10.0), DL)
    assert len(comps) == 1
    assert comps[0].to_m - comps[0].from_m == 2.0


def test_bdl_values_enter_as_half_the_detection_limit() -> None:
    hole = _hole(
        [0.001, 0.001],
        cu_flags=[ValueFlag.BELOW_DETECTION, ValueFlag.OK],
    )
    (comp,) = composite_hole(hole, CompositingParams(length_m=4.0), DL)
    assert comp.cu_pct == 0.0005  # (DL/2 + DL/2) / 2; second sample is at the DL


def test_sentinels_are_excluded_and_coverage_is_reported() -> None:
    hole = _hole(
        [0.4, None, 0.6, 0.8],
        cu_flags=[ValueFlag.OK, ValueFlag.SENTINEL, ValueFlag.OK, ValueFlag.OK],
    )
    (comp,) = composite_hole(hole, CompositingParams(length_m=8.0), DL)
    assert math.isclose(comp.cu_length, 6.0)
    assert math.isclose(comp.cu_pct or 0.0, 0.6)
    assert math.isclose(comp.au_length, 8.0)


def test_insufficient_coverage_gives_no_grade() -> None:
    hole = _hole([None, None, 0.5], cu_flags=[ValueFlag.MISSING, ValueFlag.MISSING, ValueFlag.OK])
    (comp,) = composite_hole(hole, CompositingParams(length_m=6.0, min_coverage_fraction=0.5), DL)
    assert comp.cu_pct is None


def test_gap_breaks_the_run() -> None:
    hole = _hole([0.5] * 4)
    gapped = Drillhole.create(
        hole.collar,
        hole.surveys,
        [a for i, a in enumerate(hole.assays) if i != 1],
        hole.lithologies,
    )
    comps = composite_hole(gapped, CompositingParams(length_m=8.0), DL)
    assert len(comps) == 2


def _comp(i: int, cu: float | None, au: float | None, domain: str) -> Composite:
    return Composite(
        hole_id="H",
        from_m=i * 4.0,
        to_m=(i + 1) * 4.0,
        domain=domain,
        cu_pct=cu,
        au_ppm=au,
        cu_length=4.0,
        au_length=4.0,
    )


def test_cap_composites_per_domain_with_documented_percentile() -> None:
    comps = [_comp(i, 0.01 * (i + 1), 0.1, "POR-HYP") for i in range(100)]
    comps.append(_comp(100, 30.0, 0.1, "POR-HYP"))
    comps.append(_comp(101, 30.0, 0.1, "AND-HYP"))  # too few composites: global threshold
    capped, thresholds = cap_composites(comps, cu_percentile=99.0, au_percentile=99.0, min_count=50)
    assert thresholds["POR-HYP"].cu == np.percentile([c.cu_pct for c in comps[:101]], 99.0)
    assert max(c.cu_capped_pct or 0.0 for c in capped) < 30.0
    assert capped[0].cu_capped_pct == comps[0].cu_pct  # low values unchanged
    assert all(c.cu_pct == o.cu_pct for c, o in zip(capped, comps, strict=True))  # raw kept
