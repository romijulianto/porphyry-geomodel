"""Estimation use cases wired to in-memory fakes."""

from dataclasses import replace
from typing import ClassVar

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_contacts import AnalyseContacts
from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.analyse_neighbourhood import AnalyseNeighbourhood
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.estimation_models import (
    ContactParams,
    ContactResult,
    DuplicatePairs,
    EdaParams,
    EdaResult,
    EstimationOutput,
    EstimationRequest,
    FittedVariogram,
    KnaParams,
    KnaResult,
    NeighbourhoodMetrics,
    NeighbourhoodPlan,
    ResourceParams,
    SearchRule,
    ValidationParams,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.application.fit_variograms import FitVariograms
from porphyry_geomodel.application.report_resources import ReportResources
from porphyry_geomodel.application.validate_estimate import ValidateEstimate
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.contact import BoundaryChoice
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.parent_blocks import ParentGrid
from porphyry_geomodel.domain.pit import PitEconomics
from porphyry_geomodel.domain.resource import (
    INDICATED,
    INFERRED,
    UNCLASSIFIED,
    ClassificationRules,
)
from porphyry_geomodel.domain.top_cut import TopCutRules
from porphyry_geomodel.domain.variography import (
    FitAssessment,
    FitCriteria,
    Structure,
    VariogramModel,
)


def comp(hole: str, i: int, domain: str, cu: float, au: float, x: float) -> Composite:
    return Composite(
        hole_id=hole, from_m=4.0 * i, to_m=4.0 * i + 4, domain=domain, cu_pct=cu, au_ppm=au,
        cu_length=4.0, au_length=4.0, x=x, y=0.0, z=100.0 - 4 * i,
    )  # fmt: skip


class Loader:
    def __init__(self, composites: list[Composite]) -> None:
        self.composites = composites

    def load(self) -> list[Composite]:
        return self.composites


def composites() -> list[Composite]:
    out = []
    for h in range(4):
        for i in range(40):
            out.append(comp(f"H{h}", i, "POR-HYP", 0.4 + 0.01 * i, 0.3, 10.0 * h))
            out.append(comp(f"H{h}", i + 50, "VCL-HYP", 0.05, 0.04, 10.0 * h + 5))
        out.append(comp(f"H{h}", 90, "VCL-SUP", 1.0, 0.2, 10.0 * h))
        out.append(comp(f"H{h}", 91, "DYK-HYP", 0.01, 0.01, 10.0 * h))
    out.append(replace(comp("H0", 99, "VCL-OXD", 0.1, 0.1, 0.0), cu_pct=None))
    return out


def test_analyse_domains_groups_caps_and_excludes_waste() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(20.0, 50.0), top_cut=TopCutRules(min_n=10))
    ).execute()
    assert set(eda.domains) == {"POR_HYP", "HALO_HYP", "SUPERGENE"}
    assert eda.waste_composites == 4
    por = eda.domains["POR_HYP"]
    assert por.n == 160
    assert por.n_holes == 4
    # a smooth grade ramp has no outlier population: no cap, nothing removed (AC25)
    assert por.cap["cu"] is None
    assert por.top_cut["cu"].metal_removed == 0.0
    assert por.capped["cu"].maximum == pytest.approx(por.raw["cu"].maximum)
    assert eda.samples["POR_HYP"].weights["cu"].sum() == pytest.approx(160)
    assert por.decluster["cu"].declustered_mean == pytest.approx(min(por.decluster["cu"].means))
    assert por.decluster["cu"].declustered_mean > 0
    assert np.isfinite(por.correlation) or np.isnan(por.correlation)


class CountingFitter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        self.calls.append((request.domain, request.element))
        model = VariogramModel(
            0.01,
            (Structure("spherical", 0.1, (50.0, 40.0, 30.0)),),
            315.0,
            request.element,
            request.domain,
        )
        return FittedVariogram(model, (), len(request.values), float(np.var(request.values)))


def test_small_domains_borrow_the_model_of_the_largest() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fitter = CountingFitter()
    fits = FitVariograms(fitter, VariographyParams(min_composites=100)).execute(eda)
    assert {d for d, _ in fitter.calls} == {"POR_HYP", "HALO_HYP"}
    assert fits[("SUPERGENE", "cu")].borrowed_from in {"POR_HYP", "HALO_HYP"}
    assert fits[("SUPERGENE", "cu")].model.domain == "SUPERGENE"
    assert fits[("POR_HYP", "au")].borrowed_from is None


def sheet(code: str, holes: int, per_hole: int, cu: float, step: float) -> list[Composite]:
    """A flat sheet drilled by vertical holes on a line: ``per_hole`` 4 m composites each."""
    return [
        Composite(
            hole_id=f"{code}{h}",
            from_m=4.0 * i,
            to_m=4.0 * i + 4,
            domain=code,
            cu_pct=cu + step * ((h + i) % 3),
            au_ppm=0.5 * cu + step * (h % 2),
            cu_length=4.0,
            au_length=4.0,
            x=25.0 * h,
            y=10.0 * (h % 4),
            z=300.0 - 4 * i,
        )
        for h in range(holes)
        for i in range(per_hole)
    ]


def test_a_sparse_thin_domain_borrows_from_the_best_drilled_sheet_in_its_own_frame() -> None:
    body = [
        comp(f"B{h}", i, "POR-HYP", 0.4 + 0.01 * i, 0.3, 10.0 * h)
        for h in range(4)
        for i in range(60)
    ]
    data = (
        body
        + sheet("VCL-OXD", 30, 1, 0.02, 0.01)  # 30 holes, 30 composites: the best-drilled sheet
        + sheet("VCL-LCH", 10, 5, 0.01, 0.002)  # more composites, fewer holes
        + sheet("VCL-SUP", 6, 2, 0.3, 0.1)  # too few composites to fit
    )
    eda = AnalyseDomains(
        Loader(data), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fits = FitVariograms(CountingFitter(), VariographyParams(min_composites=20)).execute(eda)
    sup, donor = fits[("SUPERGENE", "cu")], fits[("OXIDE", "cu")]
    # a sheet borrows from the sheet drilled by the most holes, not from the largest body
    assert sup.borrowed_from == "OXIDE"
    assert fits[("SUPERGENE", "au")].borrowed_from == "OXIDE"
    # unfolded against its own base, not the donor's
    assert sup.thin
    assert sup.frame is not None
    assert sup.frame is not donor.frame
    assert np.allclose(sup.frame.z, [294.0] * 6)  # bottom of the deepest composite
    # the sill is the borrower's own variance; the model's shape (relative nugget, ranges) is the donor's
    var = float(np.var(eda.samples["SUPERGENE"].values["cu"]))
    assert sup.sample_variance == pytest.approx(var)
    assert sup.model.total_sill == pytest.approx(
        donor.model.total_sill * var / donor.sample_variance
    )
    assert sup.model.nugget / sup.sample_variance == pytest.approx(
        donor.model.nugget / donor.sample_variance
    )
    assert sup.model.structures[0].ranges == donor.model.structures[0].ranges
    assert sup.model.domain == "SUPERGENE"
    assert sup.n_samples == 12


def small_blocks() -> BlockModel:
    d = BlockModelDefinition(-5.0, -5.0, 0.0, 10.0, 10.0, 10.0, 6, 2, 11)
    n = d.n_blocks
    lith = np.full(n, 2, dtype=np.int8)  # POR
    weath = np.full(n, 3, dtype=np.int8)  # HYP
    cen = d.centroids()
    lith[cen[:, 0] > 25] = 1  # VCL, hypogene: HALO_HYP
    lith[cen[:, 2] > 90] = -1
    weath[cen[:, 2] > 90] = -1
    return BlockModel(d, lith, weath)


class FakeEstimator:
    def __init__(self, name: str, value: float, efficiency: float = 0.8) -> None:
        self.name, self.value, self.requests = name, value, []  # type: ignore[var-annotated]
        self.efficiency = efficiency

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        self.requests.append(request)
        n = len(request.centroids)
        est = np.full(n, self.value)
        est[request.centroids[:, 2] > 80] = np.nan  # the top rows are out of range
        z = np.zeros(n, dtype=np.int64)
        return EstimationOutput(
            est, np.full(n, 0.01), np.full(n, 0.9), z + 6, z + 4, np.full(n, 40.0),
            efficiency=np.full(n, self.efficiency),
        )  # fmt: skip


def estimators(efficiency: float = 0.8) -> dict[str, FakeEstimator]:
    return {
        "ok": FakeEstimator("ok", 0.45, efficiency),
        "nn": FakeEstimator("nn", 0.5),
        "idw": FakeEstimator("idw", 0.4),
    }


def fitted(eda: EdaResult) -> dict[tuple[str, str], FittedVariogram]:
    f = CountingFitter()
    return FitVariograms(f, VariographyParams(min_composites=10)).execute(eda)


def test_estimate_grades_restricts_to_domain_blocks_and_adds_extra_columns() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    est = estimators()
    out = EstimateGrades(est, SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    res = out.result
    por = res.domain_index == ALL_DOMAINS.index("POR_HYP")
    halo = res.domain_index == ALL_DOMAINS.index("HALO_HYP")
    assert por.any()
    assert halo.any()
    # the OK request of POR_HYP only carries POR_HYP blocks and POR_HYP samples
    first = est["ok"].requests[0]
    assert first.domain == "POR_HYP"
    assert len(first.centroids) == int(por.sum())
    assert len(first.sample_xyz) == 160
    # NN and IDW are asked only for the blocks that OK estimated
    nn_req = next(r for r in est["nn"].requests if r.domain == "POR_HYP" and r.element == "cu")
    assert len(nn_req.centroids) == int((por & ~np.isnan(res.estimates["ok"]["cu"])).sum())
    cu = res.estimates["ok"]["cu"]
    assert np.isnan(cu[~(por | halo)]).all()
    assert np.nanmax(cu) == pytest.approx(0.45)
    assert np.nanmin(cu) == pytest.approx(0.45)
    assert set(out.blocks.extra) >= {
        "cu_ok",
        "au_ok",
        "cu_kvar",
        "cu_slope",
        "class_code",
        "est_domain",
        "n_holes",
    }
    assert np.nanmax(res.class_code) == 2.0  # 4 holes at 40 m with slope 0.9: Indicated
    assert res.estimated("cu").sum() == (~np.isnan(cu)).sum()
    assert (res.density[res.estimated("cu")] > 2.0).all()


def test_classes_follow_the_kriging_efficiency_and_the_first_structure_range() -> None:
    """Spec 005 AC95: the estimate passes its Cu kriging efficiency, the reduced distance to the
    nearest composite in the first-structure metric and the 3D distance to the classification."""
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fits = fitted(eda)  # one structure of 50 / 40 / 30 m: the ellipsoid is 2/3 of it
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fits
    )  # type: ignore[arg-type]
    res = out.result
    estimated = res.estimated("cu")
    assert {"cu_ke", "nearest_m", "range_ratio"} <= set(out.blocks.extra)
    assert res.efficiency is not None
    assert res.efficiency["cu"][estimated] == pytest.approx(0.8)
    assert res.nearest_m is not None
    assert res.range_ratio is not None
    assert res.raw_class_code is not None  # before the smoothing votes
    # every stock block lies within sqrt(101) m of a hole: inside the 33 / 27 / 20 m ellipsoid
    por = estimated & (res.domain_index == ALL_DOMAINS.index("POR_HYP"))
    assert por.any()
    assert (res.nearest_m[por] <= np.sqrt(101.0) + 1e-9).all()
    assert (res.range_ratio[por] < 1.0).all()
    assert (res.raw_class_code[por] == INDICATED).all()
    # the halo composites sit 100 m and more below the halo blocks: beyond the 90 m Inferred limit
    halo = estimated & (res.domain_index == ALL_DOMAINS.index("HALO_HYP"))
    assert halo.any()
    assert (res.nearest_m[halo] > 90.0).all()
    assert (res.raw_class_code[halo] == UNCLASSIFIED).all()
    # an efficiency below 0.30 makes the stock blocks Inferred
    low = EstimateGrades(estimators(efficiency=0.2), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fits
    )  # type: ignore[arg-type]
    assert low.result.raw_class_code is not None
    assert (low.result.raw_class_code[por] == INFERRED).all()
    # a first structure of 3 m puts the nearest composite outside the ellipsoid: Inferred
    tiny = {
        k: replace(
            f, model=replace(f.model, structures=(Structure("spherical", 0.1, (3.0, 3.0, 3.0)),))
        )
        for k, f in fits.items()
    }
    far = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, tiny
    )  # type: ignore[arg-type]
    assert far.result.range_ratio is not None
    assert far.result.raw_class_code is not None
    outside = por & (far.result.range_ratio > 1.0)
    assert outside.any()
    assert (far.result.raw_class_code[outside] == INFERRED).all()


def test_class_smoothing_never_lifts_a_block_near_a_low_confidence_hole_above_inferred() -> None:
    # H0 runs down x = 0, y = 0; with a 6 m radius only that column of blocks is near it, so in
    # every bench it is one Inferred block among Indicated neighbours that the majority filter
    # would vote back to Indicated. The cap (WS-C) must hold after the smoothing (WS-A).
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    resource = ResourceParams(rules=ClassificationRules(low_confidence_radius_m=6.0))
    out = EstimateGrades(
        estimators(), SearchRule(), resource, low_confidence_holes=frozenset({"H0"})
    ).execute(small_blocks(), eda, fitted(eda))  # type: ignore[arg-type]
    res = out.result
    cen = small_blocks().definition.centroids()
    estimated = ~np.isnan(res.class_code)
    near = (np.hypot(cen[:, 0], cen[:, 1]) < 1.0) & estimated
    stock = estimated & (res.domain_index == ALL_DOMAINS.index("POR_HYP"))
    assert near.sum() >= 3
    assert res.raw_class_code is not None
    assert (res.raw_class_code[near] == INFERRED).all()
    assert (res.class_code[near] == INFERRED).all()
    assert (res.class_code[stock & ~near] == INDICATED).all()
    assert (out.blocks.extra["class_code"][near] == INFERRED).all()


def test_blocks_too_far_below_the_drilling_are_not_estimated() -> None:
    """Spec 004 AC69: no grade is extrapolated beyond a stated depth below the deepest
    composite of the domain in the block's footprint."""
    shallow = [  # POR composites from z = 100 down to z = 60 only
        c for c in composites() if not (c.domain == "POR-HYP" and c.z < 60.0)
    ]
    eda = AnalyseDomains(
        Loader(shallow), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    resource = ResourceParams(max_below_data_m=25.0)
    out = EstimateGrades(estimators(), SearchRule(), resource).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    below = out.blocks.extra["below_data_m"]
    por = out.result.domain_index == ALL_DOMAINS.index("POR_HYP")
    z = out.blocks.definition.centroids()[:, 2]
    assert below[por & (z > 60.0)] == pytest.approx(0.0)
    assert below[por & (z == 25.0)] == pytest.approx(35.0)
    cu = out.result.estimates["ok"]["cu"]
    assert np.isnan(cu[por & (below > 25.0)]).all()  # beyond the limit: not estimated
    assert np.isnan(out.result.estimates["nn"]["cu"][por & (below > 25.0)]).all()
    assert np.isfinite(cu[por & (below <= 25.0) & (z < 80.0)]).all()
    assert (
        np.isnan(out.result.class_code[por & (below > 25.0)]).all()
        or (out.result.class_code[por & (below > 25.0)] == 0).all()
    )
    assert out.result.below_data_limit_m == 25.0


def test_stock_blocks_without_a_stock_intercept_nearby_are_estimated_but_not_classed() -> None:
    """ADR-0026: a stock block farther than the stated distance from every stock composite
    sits where the modelled stock outline is extrapolated; it keeps its grade but no class, and
    the class smoothing cannot lift it back."""
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    # stock composites lie on y = 0; the blocks of the y = 10 row are 10 m or more away. The
    # halo composites lie 100 m and more below the halo blocks: a 500 m Inferred limit classes
    # the halo blocks, so the test shows that the support rule leaves them alone.
    resource = ResourceParams(
        support_max_distance_m=5.0, rules=ClassificationRules(inferred_max_nearest_m=500.0)
    )
    out = EstimateGrades(estimators(), SearchRule(), resource).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    res = out.result
    cen = small_blocks().definition.centroids()
    por = (res.domain_index == ALL_DOMAINS.index("POR_HYP")) & ~np.isnan(res.class_code)
    halo = (res.domain_index == ALL_DOMAINS.index("HALO_HYP")) & ~np.isnan(res.class_code)
    far = por & (cen[:, 1] > 5.0)
    near = por & (cen[:, 1] < 5.0)
    assert far.sum() >= 3
    assert near.sum() >= 3
    assert np.isfinite(res.estimates["ok"]["cu"][far]).all()  # still estimated
    assert (res.class_code[far] == 0).all()  # Unclassified, after the smoothing too
    assert res.raw_class_code is not None
    assert (res.raw_class_code[far] == 0).all()
    assert (res.class_code[near] == INDICATED).all()
    assert (res.class_code[halo & (cen[:, 1] > 5.0)] == INFERRED).all()  # stock only
    assert res.n_unsupported == int(far.sum())
    assert res.support_limit_m == 5.0
    # without the rule the same blocks are classed
    off = EstimateGrades(
        estimators(), SearchRule(), ResourceParams(support_max_distance_m=None)
    ).execute(small_blocks(), eda, fitted(eda))  # type: ignore[arg-type]
    assert (off.result.class_code[far] == INDICATED).all()
    assert off.result.n_unsupported == 0


def test_estimate_grades_requires_all_estimators() -> None:
    with pytest.raises(ValueError, match="missing estimators"):
        EstimateGrades({"ok": FakeEstimator("ok", 1.0)})  # type: ignore[dict-item]


class FakeTruth:
    def __init__(self, cu: float) -> None:
        self.cu = cu

    def at(self, xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
        n = len(xyz)
        return np.full(n, self.cu), np.full(n, 0.3), 0.0


def test_validation_mean_check_truth_errors_and_swaths() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    v = ValidateEstimate(FakeTruth(0.44), ValidationParams(swath_width_m=20.0)).execute(
        out.blocks, eda, out.result
    )
    por = next(m for m in v.mean_checks if m.domain == "POR_HYP" and m.element == "cu")
    assert por.ok_mean == pytest.approx(0.45)
    # ADR-0007: the gate compares OK with the nearest-neighbour mean (0.45 against 0.50: -10 %)
    assert por.nn_mean == pytest.approx(0.5)
    assert por.ok_vs_nn == pytest.approx(-0.1)
    assert por.gated
    assert not por.passed
    assert por.truth_mean == pytest.approx(0.44)
    # the cell-declustered mean stays a diagnostic with its cell size; one candidate size has
    # no interior minimum
    assert por.cell_size_m == 30.0
    assert not por.interior_minimum
    assert por.relative_difference == pytest.approx(
        (0.45 - por.declustered_mean) / por.declustered_mean
    )
    close = ValidateEstimate(None, ValidationParams(mean_tolerance=0.11)).execute(
        out.blocks, eda, out.result
    )
    assert next(m for m in close.mean_checks if m.domain == "POR_HYP").passed
    allm = next(t for t in v.truth if t.domain == "ALL" and t.element == "cu").metrics
    assert allm["ok"].rmse == pytest.approx(0.01)
    assert allm["nn"].rmse == pytest.approx(0.06)
    assert v.ok_beats_nn["cu"]
    assert ("ALL", "cu", "x") in v.swaths
    assert ("POR_HYP", "au", "z") in v.swaths
    assert "truth" in v.swaths[("ALL", "cu", "x")].means
    without = ValidateEstimate(None).execute(out.blocks, eda, out.result)
    assert without.truth == ()
    assert without.ok_beats_nn == {}


def test_validation_compares_each_class_with_the_truth() -> None:
    """Spec 004 AC69: is a class that grades higher better material, or a worse estimate?"""
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    v = ValidateEstimate(FakeTruth(0.44), ValidationParams(swath_width_m=20.0)).execute(
        out.blocks, eda, out.result
    )
    by_class = [t for t in v.truth if t.resource_class != "all"]
    assert by_class
    assert {t.resource_class for t in by_class} <= {"Indicated", "Inferred"}
    assert {t.domain for t in by_class} <= {"ALL", "POR_HYP"}
    t = next(t for t in by_class if t.domain == "ALL" and t.element == "cu")
    assert t.truth_mean == pytest.approx(0.44)
    klass = out.result.class_code
    n_class = int(
        (
            (klass == (2 if t.resource_class == "Indicated" else 1)) & out.result.estimated("cu")
        ).sum()
    )
    assert 0 < t.metrics["ok"].n <= n_class
    # the domain rows stay one per domain and element
    rows = [(x.domain, x.element) for x in v.truth if x.resource_class == "all"]
    assert len(rows) == len(set(rows))


class MemoryStore:
    def __init__(self, blocks: BlockModel) -> None:
        self.blocks = blocks

    def load(self) -> BlockModel:
        return self.blocks

    def save(self, model: BlockModel, notes: dict[str, object] | None = None) -> None:
        self.blocks = model


def test_report_resources_tonnage_and_class_split() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    blocks = small_blocks()
    # the halo composites lie 100 m and more below the halo blocks: Inferred within 500 m
    rules = ClassificationRules(inferred_max_nearest_m=500.0)
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams(rules=rules)).execute(
        blocks, eda, fitted(eda)
    )  # type: ignore[arg-type]
    graded = replace(out.blocks, extra={**out.blocks.extra})
    result = ReportResources(MemoryStore(graded), ResourceParams(cutoffs_cu_pct=(0.2,))).execute()
    total = next(
        r for r in result.rows if r.domain == "All" and r.resource_class == "Indicated+Inferred"
    )
    n_est = int(np.isfinite(out.blocks.extra["cu_ok"]).sum())
    por_density, halo_density = 2.65, 2.60
    n_por = int(
        (
            (out.result.domain_index == ALL_DOMAINS.index("POR_HYP")) & out.result.estimated("cu")
        ).sum()
    )
    n_halo = n_est - n_por
    expected = 1000.0 * (n_por * por_density + n_halo * halo_density)
    assert total.tonnes == pytest.approx(expected)
    assert total.cu_pct == pytest.approx(0.45)
    assert result.waste_tonnes == 0.0
    assert result.classification["Indicated"] == pytest.approx(1000.0 * n_por * por_density)
    assert result.classification["Inferred"] == pytest.approx(1000.0 * n_halo * halo_density)


def test_report_resources_needs_an_estimated_block_model() -> None:
    with pytest.raises(ValueError, match="pgm estimate"):
        ReportResources(MemoryStore(small_blocks())).execute()


def test_analyse_domains_caps_an_outlier_population_and_reports_the_metal_removed() -> None:
    rng = np.random.default_rng(7)
    rows = []
    for h in range(10):
        for i in range(60):
            cu = float(np.exp(rng.normal(-1.2, 0.4)))
            rows.append(comp(f"H{h}", i, "POR-HYP", cu, 0.3, 30.0 * h))
    rows += [comp("H0", 70 + k, "POR-HYP", g, 0.3, 0.0) for k, g in enumerate((6.0, 9.0, 15.0))]
    eda = AnalyseDomains(Loader(rows), EdaParams(decluster_sizes=(30.0,))).execute()
    por = eda.domains["POR_HYP"]
    choice = por.top_cut["cu"]
    assert choice.departure
    assert por.cap["cu"] == choice.cap
    assert choice.samples_cut == 3
    assert 0.0 < choice.metal_removed < 0.2
    assert eda.samples["POR_HYP"].values["cu"].max() == pytest.approx(choice.cap)
    assert por.cap["au"] is None  # gold has no outliers here


def test_short_composites_are_excluded_from_estimation_and_statistics_are_length_weighted() -> None:
    rows = [comp("H0", i, "POR-HYP", 0.4, 0.3, 0.0) for i in range(40)]
    rows += [comp("H1", i, "POR-HYP", 0.2, 0.3, 50.0) for i in range(40)]
    # a 1 m sliver at a contact (below half the nominal 4 m) and a 2 m residual
    rows.append(replace(comp("H1", 40, "POR-HYP", 5.0, 0.3, 50.0), to_m=161.0))
    rows.append(replace(comp("H0", 40, "POR-HYP", 0.1, 0.3, 0.0), to_m=162.0))
    eda = AnalyseDomains(
        Loader(rows), EdaParams(decluster_sizes=(1.0e6,), composite_length_m=4.0)
    ).execute()
    por = eda.domains["POR_HYP"]
    assert por.n == 81
    assert por.n_short_excluded == 1
    assert eda.samples["POR_HYP"].n == 81
    assert eda.samples["POR_HYP"].lengths.min() == pytest.approx(2.0)
    # the declustered mean weights every composite by its cell weight times its length
    ds = eda.samples["POR_HYP"]
    cell = por.decluster["cu"].weights
    expected = np.average(ds.values["cu"], weights=cell * ds.lengths)
    assert por.declustered["cu"].mean == pytest.approx(expected)
    assert por.decluster["cu"].declustered_mean == pytest.approx(expected)
    assert ds.weights["cu"].sum() == pytest.approx(81)
    assert por.raw["cu"].mean == pytest.approx(np.average(ds.raw["cu"], weights=ds.lengths))


class RecordingFitter(CountingFitter):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[VariogramRequest] = []

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        self.requests.append(request)
        fit = super().fit(request)
        model = replace(fit.model, plunge_deg=60.0, rotation_deg=30.0, azimuth_deg=120.0)
        return replace(fit, model=model)


class Duplicates:
    def __init__(self, pairs: DuplicatePairs) -> None:
        self.pairs = pairs

    def load(self) -> DuplicatePairs:
        return self.pairs


def sheet_composites() -> list[Composite]:
    """Holes through a thick POR stock and a 12 m supergene sheet whose base dips east."""
    out = []
    for h in range(6):
        x = 40.0 * h
        for i in range(30):
            out.append(comp(f"H{h}", i, "POR-HYP", 0.4 + 0.01 * i, 0.3, x))
        for i in range(3):
            c = comp(f"H{h}", 40 + i, "VCL-SUP", 1.0 + 0.1 * i, 0.2, x)
            out.append(replace(c, z=50.0 - 0.25 * x - 4.0 * i))
    return out


def test_fit_variograms_unfolds_thin_domains_reuses_the_cu_orientation_and_floors_the_nugget() -> (
    None
):
    eda = AnalyseDomains(
        Loader(sheet_composites()),
        EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10)),
    ).execute()
    pairs = DuplicatePairs(
        hole_ids=("H0", "H1", "H2"),
        depth_m=np.array([2.0, 6.0, 162.0]),  # two POR samples, one supergene sample
        original={"cu": np.array([0.4, 0.5, 1.0]), "au": np.array([0.3, 0.3, 0.2])},
        duplicate={"cu": np.array([0.44, 0.45, 1.0]), "au": np.array([0.3, 0.3, 0.2])},
    )
    fitter = RecordingFitter()
    FitVariograms(
        fitter, VariographyParams(min_composites=10, thin_domain_m=30.0), None, Duplicates(pairs)
    ).execute(eda)
    by_key = {(r.domain, r.element): r for r in fitter.requests}
    por, sup = by_key[("POR_HYP", "cu")], by_key[("SUPERGENE", "cu")]
    assert not por.thin
    assert sup.thin
    # the sheet is unfolded against its base (bottom of the deepest composite, z' = 0)
    assert np.ptp(sup.xyz[:, 2]) == pytest.approx(8.0, abs=0.5)
    assert sup.xyz[:, 2].min() == pytest.approx(2.0, abs=0.5)
    # duplicates give a positive measurement-error floor only where they fall
    assert por.nugget_floor > 0
    assert sup.nugget_floor == 0
    # gold is fitted in the orientation found for copper
    assert by_key[("POR_HYP", "au")].orientation == (120.0, 60.0, 30.0)
    assert por.orientation is None
    assert len(por.hole_index) == por.xyz.shape[0] == len(por.along_m)


class FakeProbe:
    """Metrics that depend on the candidate in a known way."""

    KE: ClassVar[dict[float, float]] = {
        10.0: 0.83,
        20.0: 0.85,
        30.0: 0.860,
        40.0: 0.862,
        50.0: 0.858,
        60.0: 0.84,
    }
    SLOPE: ClassVar[dict[int, float]] = {8: 0.91, 12: 0.948, 16: 0.958, 24: 0.960, 32: 0.960}
    COVER: ClassVar[dict[int, float]] = {
        2: 1.0,
        4: 1.0,
        5: 1.0,
        6: 0.97,
        8: 0.96,
        10: 0.8,
        12: 0.7,
    }

    def __init__(self) -> None:
        self.requests: list[EstimationRequest] = []

    def evaluate(self, request: EstimationRequest) -> NeighbourhoodMetrics:
        self.requests.append(request)
        n = len(request.centroids)
        slope = np.full(n, self.SLOPE[request.search.max_samples])
        slope[: round(n * (1 - self.COVER[request.search.min_samples]))] = np.nan
        ke = np.full(n, self.KE[request.block_size[0]])
        z = np.zeros(n)
        return NeighbourhoodMetrics(slope, ke, z + 0.05, z - 0.01, np.full(n, 8, np.int64))


def test_neighbourhood_analysis_chooses_parent_block_neighbourhood_and_discretisation() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fits = fitted(eda)
    probe = FakeProbe()
    written: list[KnaResult] = []

    class Writer:
        def write(self, result: KnaResult) -> None:
            written.append(result)

    params = KnaParams(
        n_test=40, informed_m=30.0, parent_sizes=(*KnaParams().parent_sizes, (25.0, 25.0, 10.0))
    )
    result = AnalyseNeighbourhood(probe, SearchRule(), params, Writer()).execute(
        small_blocks(), eda, fits
    )
    plan = result.plan
    assert plan.parent_size == (30.0, 30.0, 10.0)  # within 0.005 of the best KE, and smaller
    assert plan.max_samples == 16  # within 0.005 of the best slope with fewer samples
    assert plan.min_samples == 8  # the largest that still estimates 95 % of the test blocks
    finest = next(
        r for r in result.rows if r.stage == "discretisation" and r.discretisation == (8, 8, 4)
    )
    chosen = next(r for r in result.rows if r.stage == "discretisation" and r.chosen)
    assert chosen.discretisation == plan.discretisation
    assert abs(chosen.block_variance_change) <= 0.01
    assert np.isnan(finest.block_variance_change) or finest.block_variance_change == 0.0
    assert any("25" in reason for reason in result.reasons)  # the non-multiple is skipped
    assert {r.domain for r in probe.requests} == {"POR_HYP", "HALO_HYP"}
    assert written == [result]


def test_kna_keeps_the_minimum_above_the_samples_one_hole_may_give() -> None:
    """Spec 004 AC74: a minimum above ``max_per_hole`` means at least two holes inform a block."""
    with pytest.raises(ValueError, match="two holes"):
        SearchRule(min_samples=4, max_per_hole=4)
    assert min(KnaParams().min_samples) > SearchRule().max_per_hole
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    params = KnaParams(n_test=40, min_samples=(2, 4, 6, 8, 10))
    result = AnalyseNeighbourhood(FakeProbe(), SearchRule(), params).execute(
        small_blocks(), eda, fitted(eda)
    )
    tried = {r.min_samples for r in result.rows if r.stage == "min samples"}
    assert tried == {6, 8, 10}
    assert result.plan.min_samples > SearchRule().max_per_hole
    assert any("2, 4" in r and "max_per_hole" in r for r in result.reasons)


def test_kna_also_sweeps_the_parent_block_at_typical_positions_and_labels_each_set() -> None:
    """Spec 004 AC74: the parent sweep runs at median-informed positions too, and every stage
    says which test positions it used."""
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    probe = FakeProbe()
    params = KnaParams(n_test=40)
    result = AnalyseNeighbourhood(probe, SearchRule(), params).execute(
        small_blocks(), eda, fitted(eda)
    )
    typical = [r for r in result.rows if r.stage == "parent size (typical)"]
    informed = [r for r in result.rows if r.stage == "parent size"]
    assert [r.parent_size for r in typical] == [r.parent_size for r in informed]
    assert not any(r.chosen for r in typical)  # reported beside the decision, not used by it
    assert any("typical" in r for r in result.reasons)
    labels = dict(result.test_positions)
    assert set(labels) == {"parent size", "parent size (typical)", "max samples", "min samples"}
    assert "within 30 m" in labels["parent size"]
    assert "median distance" in labels["parent size (typical)"]
    assert "anywhere" in labels["min samples"]


def test_contact_analysis_profiles_the_grade_and_marks_the_shared_composites() -> None:
    out = []
    for h in range(4):
        for i in range(30):  # POR above, HALO below, contact at 60 m: a smooth decrease
            domain = "POR-HYP" if i < 15 else "VCL-HYP"
            out.append(comp(f"H{h}", i, domain, 0.8 - 0.02 * i, 0.3, 10.0 * h))
    eda = AnalyseDomains(
        Loader(out), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    result = AnalyseContacts(ContactParams(bin_m=8.0, max_m=24.0)).execute(eda)
    assert result is not None
    assert result.choice.kind == "soft"
    por = result.distance["POR_HYP"]
    assert np.nanmax(por) < 0 < np.nanmin(result.distance["HALO_HYP"])
    other, shared = result.shared("POR_HYP")  # type: ignore[misc]
    assert other == "HALO_HYP"
    assert shared.any()
    assert not shared.all()
    hard = AnalyseContacts(ContactParams(mode="hard")).execute(eda)
    assert hard is not None
    assert hard.shared("POR_HYP") is None


def test_estimate_grades_on_parent_cells_with_inheritance_and_a_soft_boundary() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fits = fitted(eda)
    blocks = small_blocks()
    est = estimators()
    plan = NeighbourhoodPlan((20.0, 20.0, 10.0), (3, 3, 1), 5, 12)
    por_d = np.full(eda.samples["POR_HYP"].n, -50.0)
    halo_d = np.full(eda.samples["HALO_HYP"].n, 200.0)
    halo_d[:7] = 10.0  # seven HALO composites lie 10 m from the contact
    contacts = ContactResult(
        ContactParams(),
        {},
        BoundaryChoice("soft", 20.0, 0.0, -0.3, "test"),
        {"POR_HYP": por_d, "HALO_HYP": halo_d},
    )
    out = EstimateGrades(est, SearchRule(), ResourceParams()).execute(
        blocks, eda, fits, plan, contacts
    )  # type: ignore[arg-type]
    grid = ParentGrid.of_size(blocks.definition, plan.parent_size)
    por = out.result.domain_index == ALL_DOMAINS.index("POR_HYP")
    first = est["ok"].requests[0]
    assert first.domain == "POR_HYP"
    assert first.block_size == plan.parent_size
    assert first.discretisation == plan.discretisation
    assert (first.search.min_samples, first.search.max_samples) == (5, 12)
    assert len(first.centroids) == len(np.unique(grid.parent_index()[por]))
    assert len(first.sample_xyz) == 160 + 7  # its own composites and the shared HALO ones
    # every POR sub-block of an estimated parent inherits the parent value
    cu = out.result.estimates["ok"]["cu"]
    assert np.nanmax(cu[por]) == pytest.approx(0.45)
    assert out.result.plan == plan


class GradientTruth:
    """True Cu rises 0.01 % per metre east; Au is flat."""

    def at(self, xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
        return 0.4 + 0.01 * xyz[:, 0], np.full(len(xyz), 0.3), 0.0


def test_validation_at_parent_support_informed_swaths_and_leave_one_hole_out() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    plan = NeighbourhoodPlan((20.0, 20.0, 10.0), (2, 2, 1), 5, 12)
    blocks = small_blocks()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        blocks, eda, fitted(eda), plan
    )  # type: ignore[arg-type]
    loho = FakeEstimator("ok", 0.5)
    v = ValidateEstimate(GradientTruth(), ValidationParams(swath_width_m=20.0), None, loho).execute(
        out.blocks, eda, out.result
    )
    # truth averaged over the sub-blocks of each parent cell and domain, then compared
    grid = ParentGrid.of_size(blocks.definition, plan.parent_size)
    est = out.result
    sel = est.estimated("cu") & (est.domain_index == ALL_DOMAINS.index("POR_HYP"))
    keys = grid.parent_index()[sel]
    x = blocks.definition.centroids()[sel, 0]
    truth = np.array([np.mean(0.4 + 0.01 * x[keys == k]) for k in np.unique(keys)])
    por = next(t for t in v.truth if t.domain == "POR_HYP" and t.element == "cu")
    assert por.support == "parent"
    assert por.metrics["ok"].n == len(truth)
    assert por.metrics["ok"].rmse == pytest.approx(float(np.sqrt(np.mean((0.45 - truth) ** 2))))
    # swaths count informed blocks only and keep the composite counts for the bars
    swath = v.swaths[("ALL", "cu", "x")]
    informed = est.estimated("cu") & (est.class_code >= 1)
    assert swath.counts["ok"].sum() == int(informed.sum())
    assert swath.counts["composites"].sum() > 0
    # leave-one-hole-out: each hole re-estimated from the others at point support
    requests = [r for r in loho.requests if r.domain == "POR_HYP" and r.element == "cu"]
    assert len(requests) == 4
    assert all(len(r.sample_xyz) == 120 and len(r.centroids) == 40 for r in requests)
    assert all(r.discretisation == (1, 1, 1) for r in requests)
    cv = next(c for c in v.cross_validation if c.domain == "POR_HYP" and c.element == "cu")
    assert cv.metrics.n > 0
    # the fake returns 0.5 below 80 m elevation, where the POR composites average 0.62 % Cu
    assert cv.metrics.bias == pytest.approx(0.5 - 0.62)


class EverythingSolver:
    def __init__(self) -> None:
        self.values: np.ndarray | None = None

    def solve(self, values: np.ndarray, arcs: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
        self.values = values
        return values > 0  # the test only needs a deterministic selection


def test_resource_statement_inside_the_pit_by_metallurgical_domain_and_nsr() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    solver = EverythingSolver()
    params = ResourceParams(pit=PitEconomics(), pit_cell_m=(20.0, 20.0, 10.0))
    result = ReportResources(MemoryStore(out.blocks), params, None, solver).execute()
    assert solver.values is not None
    assert (
        len(solver.values)
        == ParentGrid.of_size(out.blocks.definition, (20.0, 20.0, 10.0)).n_parents
    )
    hyp = [r for r in result.statement if r.met_domain == "hypogene"]
    assert {r.resource_class for r in hyp} >= {"Indicated", "Total"}
    total = next(r for r in hyp if r.resource_class == "Total")
    # every estimated block has 0.45 % Cu and 0.3 g/t Au: NSR well above the cut-off
    assert total.cu_pct == pytest.approx(0.45)
    assert total.nsr_usd_t > params.pit.cutoff_nsr
    assert result.pit is not None
    # the class profile carries the evidence of the rule (spec 005 AC95): the fake kriging
    # efficiency of 0.8 and stock blocks within sqrt(101) m of a composite
    prof = {c.resource_class: c for c in result.class_profiles}
    assert prof["Indicated"].kriging_efficiency == pytest.approx(0.8)
    assert prof["Indicated"].nearest_m <= np.sqrt(101.0) + 1e-9
    assert result.pit.ore_tonnes == pytest.approx(total.tonnes)
    assert result.pit.total_tonnes >= result.pit.ore_tonnes


def test_pit_cell_that_does_not_group_whole_blocks_falls_back_to_the_block() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    solver = EverythingSolver()
    params = ResourceParams(pit=PitEconomics(), pit_cell_m=(25.0, 25.0, 10.0))
    result = ReportResources(MemoryStore(out.blocks), params, None, solver).execute()
    assert solver.values is not None
    assert len(solver.values) == out.blocks.definition.n_blocks
    assert result.pit is not None
    assert result.pit.cell_size_m == (10.0, 10.0, 10.0)


class PickyFitter(RecordingFitter):
    """Gold fails the acceptance in the copper orientation and passes in its own."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        fit = super().fit(request)
        passed = request.element == "cu" or request.orientation is None
        criteria = FitCriteria()
        assessment = FitAssessment((0.05 if passed else 0.2,), 1.0, True, True, criteria)
        return replace(fit, assessment=assessment)


def test_gold_gets_its_own_orientation_when_the_copper_one_fails_its_acceptance() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fitter = PickyFitter()
    fits = FitVariograms(fitter, VariographyParams(min_composites=10)).execute(eda)
    au = [r for r in fitter.requests if r.domain == "POR_HYP" and r.element == "au"]
    assert [r.orientation is None for r in au] == [False, True]
    assert fits[("POR_HYP", "au")].assessment.passed  # type: ignore[union-attr]


class GeologyOnlyFitter(RecordingFitter):
    """Fits in a fan orientation never pass the acceptance; the geological orientation does."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        fit = super().fit(request)
        o = request.orientation
        if o is not None:
            model = replace(fit.model, azimuth_deg=o[0], plunge_deg=o[1], rotation_deg=o[2])
            fit = replace(fit, model=model)
        passed = o == (315.0, 0.0, 0.0)
        assessment = FitAssessment((0.05 if passed else 0.2,), 1.0, True, True, FitCriteria())
        return replace(fit, assessment=assessment)


def test_a_fan_orientation_that_no_fit_confirms_falls_back_to_the_geological_one() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fitter = GeologyOnlyFitter()
    fits = FitVariograms(fitter, VariographyParams(min_composites=10)).execute(eda)
    cu = [r.orientation for r in fitter.requests if r.domain == "POR_HYP" and r.element == "cu"]
    assert cu == [None, (315.0, 0.0, 0.0)]
    fit = fits[("POR_HYP", "cu")]
    assert fit.assessment is not None
    assert fit.assessment.passed
    m = fit.model
    assert (m.azimuth_deg, m.plunge_deg, m.rotation_deg) == (315.0, 0.0, 0.0)
    assert m.meta["orientation_from"].startswith("geology")
    # gold starts in the copper orientation, now the geological one, and passes there
    au = [r.orientation for r in fitter.requests if r.domain == "POR_HYP" and r.element == "au"]
    assert au == [(315.0, 0.0, 0.0)]
