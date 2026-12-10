"""Estimation use cases wired to in-memory fakes."""

from dataclasses import replace

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.estimation_models import (
    EdaParams,
    EdaResult,
    EstimationOutput,
    EstimationRequest,
    FittedVariogram,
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
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.variography import Structure, VariogramModel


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
        Loader(composites()), EdaParams(decluster_sizes=(20.0, 50.0), cap_min_count=10)
    ).execute()
    assert set(eda.domains) == {"POR_HYP", "HALO_HYP", "SUPERGENE"}
    assert eda.waste_composites == 4
    por = eda.domains["POR_HYP"]
    assert por.n == 160
    assert por.n_holes == 4
    assert por.capped["cu"].maximum <= por.raw["cu"].maximum
    assert por.cap["cu"] == pytest.approx(por.capped["cu"].maximum)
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
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), cap_min_count=10)
    ).execute()
    fitter = CountingFitter()
    fits = FitVariograms(fitter, VariographyParams(min_composites=100)).execute(eda)
    assert {d for d, _ in fitter.calls} == {"POR_HYP", "HALO_HYP"}
    assert fits[("SUPERGENE", "cu")].borrowed_from in {"POR_HYP", "HALO_HYP"}
    assert fits[("SUPERGENE", "cu")].model.domain == "SUPERGENE"
    assert fits[("POR_HYP", "au")].borrowed_from is None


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
    def __init__(self, name: str, value: float) -> None:
        self.name, self.value, self.requests = name, value, []  # type: ignore[var-annotated]

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        self.requests.append(request)
        n = len(request.centroids)
        est = np.full(n, self.value)
        est[request.centroids[:, 2] > 80] = np.nan  # the top rows are out of range
        z = np.zeros(n, dtype=np.int64)
        return EstimationOutput(
            est, np.full(n, 0.01), np.full(n, 0.9), z + 6, z + 4, np.full(n, 40.0)
        )


def estimators() -> dict[str, FakeEstimator]:
    return {
        "ok": FakeEstimator("ok", 0.45),
        "nn": FakeEstimator("nn", 0.5),
        "idw": FakeEstimator("idw", 0.4),
    }


def fitted(eda: EdaResult) -> dict[tuple[str, str], FittedVariogram]:
    f = CountingFitter()
    return FitVariograms(f, VariographyParams(min_composites=10)).execute(eda)


def test_estimate_grades_restricts_to_domain_blocks_and_adds_extra_columns() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), cap_min_count=10)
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
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), cap_min_count=10)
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


class MemoryStore:
    def __init__(self, blocks: BlockModel) -> None:
        self.blocks = blocks

    def load(self) -> BlockModel:
        return self.blocks

    def save(self, model: BlockModel) -> None:
        self.blocks = model


def test_report_resources_tonnage_and_class_split() -> None:
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), cap_min_count=10)
    ).execute()
    blocks = small_blocks()
    out = EstimateGrades(estimators(), SearchRule(), ResourceParams()).execute(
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
    assert result.classification["Indicated"] == pytest.approx(expected)


def test_report_resources_needs_an_estimated_block_model() -> None:
    with pytest.raises(ValueError, match="pgm estimate"):
        ReportResources(MemoryStore(small_blocks())).execute()
