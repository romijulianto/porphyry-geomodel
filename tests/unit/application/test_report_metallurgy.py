"""Statement basis: sequential copper, NSR curve and class by depth band (spec 004 AC69, AC72,
AC76)."""

from dataclasses import replace

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.estimation_models import (
    EdaParams,
    ResourceParams,
    SearchRule,
    SequentialCuPlan,
    SequentialCuSamples,
)
from porphyry_geomodel.application.report_resources import ReportResources
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.metallurgy import PRIMARY, SECONDARY, SOLUBLE, SpeciesRecovery
from porphyry_geomodel.domain.pit import GRAMS_PER_OZ, PitEconomics
from porphyry_geomodel.domain.resource import ClassificationRules
from porphyry_geomodel.domain.top_cut import TopCutRules
from tests.unit.application.test_estimation_usecases import (
    EverythingSolver,
    Loader,
    MemoryStore,
    composites,
    estimators,
    fitted,
    small_blocks,
)

SUP = ALL_DOMAINS.index("SUPERGENE")


def graded_with_a_supergene_layer():  # type: ignore[no-untyped-def]
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    # the halo composites lie 100 m and more below the halo blocks: Inferred within 500 m
    resource = ResourceParams(rules=ClassificationRules(inferred_max_nearest_m=500.0))
    out = EstimateGrades(estimators(), SearchRule(), resource).execute(
        small_blocks(), eda, fitted(eda)
    )  # type: ignore[arg-type]
    blocks = out.blocks
    z = blocks.definition.centroids()[:, 2]
    dom = blocks.extra["est_domain"].copy()
    layer = (z > 60.0) & np.isfinite(blocks.extra["cu_ok"])
    dom[layer] = SUP
    return replace(blocks, extra={**blocks.extra, "est_domain": dom}), layer


def samples(f_as: float, f_cn: float) -> SequentialCuSamples:
    xyz = np.array([[x, 5.0, 70.0] for x in (0.0, 10.0, 20.0, 30.0, 40.0, 50.0)])
    n = len(xyz)
    return SequentialCuSamples(xyz, ("SUPERGENE",) * n, np.full(n, f_as), np.full(n, f_cn))


def report(plan: SequentialCuPlan | None):  # type: ignore[no-untyped-def]
    blocks, layer = graded_with_a_supergene_layer()
    params = ResourceParams(
        pit=PitEconomics(), pit_cell_m=(20.0, 20.0, 10.0), sequential=plan, depth_band_m=50.0
    )
    return ReportResources(MemoryStore(blocks), params, None, EverythingSolver()).execute(), layer


def test_sequential_copper_sets_the_class_and_scales_the_recovery_of_each_block() -> None:
    rec = SpeciesRecovery()
    result, _ = report(SequentialCuPlan(samples(0.08, 0.64), rec))
    met = {r.met_domain for r in result.statement}
    assert {PRIMARY, SECONDARY, "All"} <= met
    secondary = next(
        r for r in result.statement if r.met_domain == SECONDARY and r.resource_class == "Total"
    )
    cu_rec = 0.64 * rec.secondary_cu + 0.28 * rec.primary_cu  # acid-soluble copper: no recovery
    econ = PitEconomics()
    expected = econ.payable * (
        secondary.cu_pct / 100.0 * cu_rec * econ.cu_usd_per_t
        + secondary.au_gpt * rec.secondary_au * econ.au_usd_per_oz / GRAMS_PER_OZ
    )
    assert secondary.nsr_usd_t == pytest.approx(expected)
    rows = {r.domain: r for r in result.metallurgy}
    assert "interpolated" in rows["SUPERGENE"].source
    assert rows["SUPERGENE"].n_samples == 6
    assert rows["SUPERGENE"].cu_recovery == pytest.approx(cu_rec)
    assert "assumed primary" in rows["POR_HYP"].source  # no sequential Cu in the hypogene


def test_a_few_stray_samples_do_not_turn_a_hypogene_domain_into_secondary_sulphide() -> None:
    """Three samples logged hypogene (at the base of the blanket) cannot speak for the domain."""
    sup = samples(0.08, 0.64)
    stray = np.array([[0.0, 5.0, 30.0], [10.0, 5.0, 30.0], [20.0, 5.0, 30.0]])
    plan = SequentialCuPlan(
        SequentialCuSamples(
            np.vstack([sup.xyz, stray]),
            (*sup.domain, "HALO_HYP", "HALO_HYP", "HALO_HYP"),
            np.r_[sup.f_as, np.full(3, 0.08)],
            np.r_[sup.f_cn, np.full(3, 0.64)],
        ),
        SpeciesRecovery(),
    )
    assert plan.min_domain_samples > 3
    result, _ = report(plan)
    rows = {r.domain: r for r in result.metallurgy}
    halo = rows["HALO_HYP"]
    assert halo.n_samples == 3
    assert "assumed primary" in halo.source
    assert "too few" in halo.source
    assert halo.cu_recovery == pytest.approx(SpeciesRecovery().primary_cu)
    assert "interpolated" in rows["SUPERGENE"].source  # six samples here are below 20 as well,
    # but the supergene is the domain sequential copper is assayed in: see the plan


def test_oxide_copper_has_no_flotation_route_and_drops_out_of_the_statement() -> None:
    result, _ = report(SequentialCuPlan(samples(0.70, 0.05), SpeciesRecovery()))
    assert SOLUBLE not in {r.met_domain for r in result.statement}
    rows = {r.domain: r for r in result.metallurgy}
    assert rows["SUPERGENE"].cu_recovery == 0.0


def test_nsr_curve_matches_the_statement_and_classes_are_split_by_depth_band() -> None:
    result, _ = report(SequentialCuPlan(samples(0.08, 0.64), SpeciesRecovery()))
    curve = result.nsr_curve
    assert curve is not None
    assert curve.statement_cutoff == PitEconomics().cutoff_nsr
    at = int(np.flatnonzero(curve.cutoffs == curve.statement_cutoff)[0])
    assert result.pit is not None
    assert curve.tonnes[at] == pytest.approx(result.pit.ore_tonnes)  # same basis as the statement
    assert (np.diff(curve.tonnes) <= 1e-6).all()
    total = sum(r.tonnes for r in result.depth_bands)
    assert total == pytest.approx(result.pit.ore_tonnes)
    assert {r.band for r in result.depth_bands} <= {"RL 0-50", "RL 50-100"}
    profiles = {p.resource_class: p for p in result.class_profiles}
    assert set(profiles) >= {"Indicated"}
    assert 0.0 <= profiles["Indicated"].stock_share <= 1.0


def test_sequential_copper_samples_are_located_and_coded_from_the_logs() -> None:
    from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
    from porphyry_geomodel.application.sequential_copper import locate_sequential_copper
    from porphyry_geomodel.domain.core_records import SequentialCopper
    from tests.unit.application.fakes import FakeRepository, clean_database

    db = clean_database(2)
    db = replace(
        db,
        sequential_cu=(
            SequentialCopper("H00-01", 0.20, 0.05, 0.10),  # 2-4 m: andesite, hypogene
            SequentialCopper("H00-05", 0.40, 0.04, 0.20),  # 10-12 m: porphyry, hypogene
            SequentialCopper("missing", 0.40, 0.04, 0.20),  # no such sample: skipped
            SequentialCopper("H01-02", 0.0, 0.0, 0.0),  # no copper: no ratio
        ),
    )
    traces = DesurveyHoles(FakeRepository(db)).execute(db).traces
    got = locate_sequential_copper(db, traces)
    assert got.domain == ("HALO_HYP", "POR_HYP")
    assert got.f_as == pytest.approx([0.25, 0.10])
    assert got.f_cn == pytest.approx([0.50, 0.50])
    assert got.xyz[1] == pytest.approx(traces["H00"].positions_at([11.0])[0])
