"""Classification, density, resource table and grade-tonnage maths."""

import numpy as np
import pytest

from porphyry_geomodel.domain.estimate_validation import (
    error_metrics,
    relative_difference,
    swath_profile,
)
from porphyry_geomodel.domain.resource import (
    INDICATED,
    INFERRED,
    UNCLASSIFIED,
    ClassificationRules,
    DensityTable,
    MetalPrices,
    ResourceRow,
    cap_classes,
    classify_blocks,
    first_structure_ranges,
    grade_tonnage_curve,
    nearest_distance,
    resource_table,
)
from porphyry_geomodel.domain.variography import Structure, VariogramModel


def test_classification_by_range_efficiency_slope_and_holes() -> None:
    """Spec 005 AC95 on a small grid of blocks with known support.

    Indicated: at least two holes, the nearest composite inside the first-structure range
    ellipsoid (reduced distance <= 1), kriging efficiency >= 0.30 and slope >= 0.60. Inferred:
    any other estimated block with two holes and a composite within 90 m. Else Unclassified:
    the classes nest, so a block beyond the Inferred limit is never Indicated.
    """
    rules = ClassificationRules()
    n_holes = np.array([2, 3, 2, 2, 2, 1, 2, 2, 2, 2, 3])
    ratio = np.array([0.8, 1.0, 1.2, 0.5, 0.5, 0.5, 2.0, 0.5, 0.5, 2.0, 0.5])
    nearest = np.array([30.0, 40.0, 50.0, 20.0, 20.0, 20.0, 95.0, 30.0, 30.0, 90.0, 120.0])
    ke = np.array([0.5, 0.3, 0.6, 0.29, 0.5, 0.9, 0.5, 0.5, np.nan, 0.5, 0.8])
    slope = np.array([0.9, 0.6, 0.9, 0.9, 0.59, 0.95, 0.9, 0.9, 0.9, 0.9, 0.9])
    estimated = np.array([True] * 7 + [False] + [True] * 3)
    code = classify_blocks(n_holes, ratio, nearest, ke, slope, estimated, rules)
    assert code[0] == INDICATED
    assert code[1] == INDICATED  # every threshold is inclusive
    assert code[2] == INFERRED  # nearest composite outside the first-structure ellipsoid
    assert code[3] == INFERRED  # efficiency below 0.30
    assert code[4] == INFERRED  # slope below 0.60
    assert code[5] == UNCLASSIFIED  # one hole only
    assert code[6] == UNCLASSIFIED  # nearest composite beyond 90 m
    assert np.isnan(code[7])  # not estimated
    assert code[8] == INFERRED  # no efficiency: never Indicated
    assert code[9] == INFERRED  # 90 m is still inside the Inferred limit
    assert code[10] == UNCLASSIFIED  # inside a long first structure, but 120 m from a composite


def test_first_structure_ellipsoid_of_a_nested_and_a_single_structure_model() -> None:
    nested = VariogramModel(
        0.2,
        (
            Structure("spherical", 0.2, (103.0, 10000.0, 412.0), (False, True, False)),
            Structure("spherical", 0.6, (67.0, 25.0, 84.0)),
        ),
        315.0,
    )
    assert first_structure_ranges(nested, 2.0 / 3.0) == (67.0, 25.0, 84.0)  # the shortest
    single = VariogramModel(0.3, (Structure("spherical", 0.7, (168.0, 151.0, 92.0)),), 150.0)
    assert first_structure_ranges(single, 2.0 / 3.0) == pytest.approx(
        (112.0, 151 * 2 / 3, 61.333), abs=1e-3
    )
    sheet = VariogramModel(
        0.5, (Structure("spherical", 0.7, (395.0, 303.0, 10000.0), (False, False, True)),), 120.0
    )
    # a zonal axis keeps its declared cap: no limit across a sheet
    assert first_structure_ranges(sheet, 2.0 / 3.0)[2] == 10000.0


def test_nearest_distance_euclidean_and_in_a_scaled_metric() -> None:
    samples = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0]])
    points = np.array([[30.0, 40.0, 0.0], [90.0, 0.0, 0.0], [0.0, 0.0, -60.0]])
    assert nearest_distance(points, samples) == pytest.approx([50.0, 10.0, 60.0])
    # an ellipsoid of 100 m east-west, 50 m north-south, 20 m vertical
    axes = np.eye(3)
    ratio = nearest_distance(points, samples, axes, (100.0, 50.0, 20.0))
    assert ratio == pytest.approx([np.hypot(0.3, 0.8), 0.1, 3.0])
    assert np.isinf(nearest_distance(points, samples[:0])).all()


def test_a_low_confidence_hole_caps_the_class_at_inferred() -> None:
    n = 3
    args = (
        np.array([4, 4, 1]),
        np.full(n, 0.5),
        np.full(n, 30.0),
        np.full(n, 0.6),
        np.full(n, 0.9),
    )
    estimated = np.array([True, True, True])
    flagged = np.array([False, True, True])
    code = classify_blocks(*args, estimated, ClassificationRules(), low_confidence=flagged)
    assert code.tolist() == [INDICATED, INFERRED, UNCLASSIFIED]  # a cap never raises a class


def test_cap_classes_lowers_only_the_masked_estimated_blocks() -> None:
    codes = np.array([INDICATED, INDICATED, np.nan, UNCLASSIFIED, INFERRED])
    mask = np.array([True, False, True, True, True])
    out = cap_classes(codes, mask, INFERRED)
    assert out[[0, 1, 3, 4]].tolist() == [INFERRED, INDICATED, UNCLASSIFIED, INFERRED]
    assert np.isnan(out[2])


def test_measured_is_off_by_default_and_needs_all_tests_when_on() -> None:
    args = (
        np.array([6]), np.array([0.2]), np.array([10.0]), np.array([0.8]), np.array([0.95]),
        np.array([True]),
    )  # fmt: skip
    assert classify_blocks(*args, ClassificationRules())[0] == INDICATED
    on = ClassificationRules(measured_max_range_ratio=0.5)
    assert classify_blocks(*args, on)[0] == 3.0
    strict = ClassificationRules(measured_max_range_ratio=0.5, measured_min_efficiency=0.9)
    assert classify_blocks(*args, strict)[0] == INDICATED


def test_density_by_weathering_and_lithology() -> None:
    lith = np.array([0, 1, 2, 3, 1, 1, -1], dtype=np.int8)
    weath = np.array([3, 3, 3, 3, 2, 0, -1], dtype=np.int8)
    d = DensityTable().of_blocks(lith, weath)
    assert d[:4].tolist() == [2.70, 2.60, 2.65, 2.70]
    assert d[4] == 2.50
    assert d[5] == 2.30
    assert np.isnan(d[6])


def test_cu_equivalent_is_monotonic_in_gold() -> None:
    p = MetalPrices()
    cueq = p.cu_equivalent(np.array([0.5, 0.5]), np.array([0.0, 1.0]))
    assert cueq[0] == 0.5
    assert cueq[1] > 0.5
    # hand calculation: 1 g/t x (2300/31.1035 x 0.70) / (9000/100 x 0.88)
    assert cueq[1] - 0.5 == pytest.approx((2300 / 31.1034768 * 0.70) / (90 * 0.88))


def test_resource_table_conserves_tonnes_and_applies_the_cutoff() -> None:
    t = np.array([1e6, 2e6, 1e6, 4e6])
    cu = np.array([0.5, 0.25, 0.1, 0.45])
    au = np.array([0.4, 0.2, 0.1, 0.3])
    domain = np.array(["POR_HYP", "POR_HYP", "HALO_HYP", "HALO_HYP"])
    cls = np.array(["Indicated", "Inferred", "Inferred", "Indicated"])
    rows = resource_table(t, cu, au, domain, cls, (0.2, 0.4), MetalPrices())

    def pick(d: str, c: str, k: float) -> ResourceRow:
        return next(r for r in rows if (r.domain, r.resource_class, r.cutoff_cu_pct) == (d, c, k))

    r = pick("All", "Indicated+Inferred", 0.2)
    assert r.tonnes == pytest.approx(7e6)  # the 0.1 % block is below the cut-off
    assert r.cu_pct == pytest.approx((1 * 0.5 + 2 * 0.25 + 4 * 0.45) / 7)
    assert r.cu_kt == pytest.approx(r.tonnes * r.cu_pct / 100 / 1000)
    assert r.au_koz == pytest.approx(r.tonnes * r.au_gpt / 31.1034768 / 1000)
    r4 = pick("All", "Indicated", 0.4)
    assert r4.tonnes == pytest.approx(5e6)
    assert pick("HALO_HYP", "Inferred", 0.4).tonnes == 0.0
    assert np.isnan(pick("HALO_HYP", "Inferred", 0.4).cu_pct)
    assert pick("POR_HYP", "Indicated", 0.2).tonnes == pytest.approx(1e6)


def test_grade_tonnage_curve_is_monotone() -> None:
    rng = np.random.default_rng(1)
    t = rng.uniform(1e5, 1e6, 500)
    cu = rng.gamma(2.0, 0.2, 500)
    au = cu * 0.8
    cuts = np.arange(0, 1.0, 0.1)
    tt, gcu, gau = grade_tonnage_curve(t, cu, au, cuts)
    assert (np.diff(tt) <= 0).all()
    assert (np.diff(gcu[np.isfinite(gcu)]) >= -1e-12).all()
    assert tt[0] == pytest.approx(t.sum())
    assert gau[0] == pytest.approx(np.average(au, weights=t))


def test_error_metrics_swath_and_relative_difference() -> None:
    est = np.array([1.0, 2.0, 3.0, np.nan])
    true = np.array([1.5, 2.0, 2.0, 4.0])
    m = error_metrics(est, true)
    assert m.n == 3
    assert m.rmse == pytest.approx(np.sqrt((0.25 + 0 + 1.0) / 3))
    assert m.bias == pytest.approx((-0.5 + 0 + 1.0) / 3)
    assert np.isnan(error_metrics(np.array([np.nan]), np.array([1.0])).rmse)
    assert relative_difference(1.04, 1.0) == pytest.approx(0.04)
    assert np.isnan(relative_difference(1.0, 0.0))
    edges = np.array([0.0, 10.0, 20.0, 30.0])
    prof = swath_profile(
        {"a": (np.array([1.0, 2.0, 15.0, 99.0]), np.array([2.0, 4.0, 6.0, 8.0]))}, edges
    )
    assert prof.means["a"][0] == pytest.approx(3.0)
    assert prof.means["a"][1] == pytest.approx(6.0)
    assert np.isnan(prof.means["a"][2])
    assert prof.counts["a"].tolist() == [2, 1, 0]
