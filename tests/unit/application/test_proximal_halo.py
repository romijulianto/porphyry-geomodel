"""Proximal-halo sub-domain through the estimation chain (spec 004 AC70)."""

from dataclasses import replace

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.define_halo import DefineProximalHalo
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.estimation_models import (
    ContactParams,
    ContactResult,
    EdaParams,
    HaloParams,
    ResourceParams,
    SearchRule,
)
from porphyry_geomodel.domain.contact import BoundaryChoice
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.top_cut import TopCutRules
from tests.unit.application.test_estimation_usecases import (
    Loader,
    comp,
    composites,
    estimators,
    fitted,
    small_blocks,
)


def with_halo_in_the_grid():  # type: ignore[no-untyped-def]
    """The usual composites, with the halo ones moved up into the block grid (z 85 to 7)."""
    out = [c for c in composites() if c.domain != "VCL-HYP"]
    for h in range(4):
        for i in range(40):
            c = comp(f"H{h}", i + 50, "VCL-HYP", 0.05, 0.04, 10.0 * h + 5)
            out.append(replace(c, z=85.0 - 2.0 * i))
    return out


class BruteDistance:
    """Distance from each cell centre to the nearest masked cell centre."""

    def distance(self, mask: np.ndarray, spacing: tuple[float, float, float]) -> np.ndarray:
        idx = np.argwhere(np.ones_like(mask)) * np.array(spacing)
        hit = np.argwhere(mask) * np.array(spacing)
        d = np.sqrt(((idx[:, None, :] - hit[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
        return d.reshape(mask.shape)


def eda_of(proximal=None):  # type: ignore[no-untyped-def]
    return AnalyseDomains(
        Loader(with_halo_in_the_grid()),
        EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10)),
    ).execute(proximal)


def test_the_halo_is_split_at_the_stated_distance_from_the_modelled_stock() -> None:
    blocks = small_blocks()
    written = []

    class Writer:
        def write(self, result) -> None:  # type: ignore[no-untyped-def]
            written.append(result)

    halo = DefineProximalHalo(BruteDistance(), HaloParams(distance_m=15.0), Writer()).execute(
        blocks, eda_of()
    )
    assert halo.distance_m == 15.0
    assert "configuration" in halo.reason
    x = blocks.definition.centroids()[:, 0]
    ground = blocks.in_ground
    near, far = ground & (x == 30.0), ground & (x == 40.0)
    assert halo.block_distance[near] == pytest.approx(10.0)  # one block from the stock
    assert halo.proximal[near].all()
    assert not halo.proximal[far].any()
    eda = eda_of(halo.proximal_at)
    # halo composites in modelled-stock or first halo blocks are proximal, the rest distal
    assert eda.samples["HALO_PROX"].n == 120
    assert eda.samples["HALO_HYP"].n == 40
    split = halo.apply(blocks)
    assert set(split.extra) >= {"halo_prox", "stock_dist_m"}
    assert written == [halo]
    trends = dict(halo.trends)
    assert set(trends) == {"halo (undivided)", "proximal", "distal"}


def test_without_enough_evidence_the_halo_is_not_split() -> None:
    halo = DefineProximalHalo(BruteDistance(), HaloParams(min_count=1000)).execute(
        small_blocks(), eda_of()
    )
    assert halo.distance_m == 0.0
    assert not halo.proximal.any()
    assert "not split" in halo.reason


def test_the_proximal_halo_is_estimated_from_its_own_composites_and_shares_across_soft_contacts() -> (
    None
):
    blocks = small_blocks()
    halo = DefineProximalHalo(BruteDistance(), HaloParams(distance_m=15.0)).execute(
        blocks, eda_of()
    )
    eda = eda_of(halo.proximal_at)
    split = halo.apply(blocks)
    est = estimators()
    prox_d = np.full(eda.samples["HALO_PROX"].n, -5.0)
    dist_d = np.full(eda.samples["HALO_HYP"].n, 100.0)
    dist_d[:3] = 5.0  # three distal composites lie 5 m from the proximal halo
    soft = ContactResult(
        replace(ContactParams(), pair=("HALO_PROX", "HALO_HYP")),
        {},
        BoundaryChoice("soft", 10.0, 0.0, -0.1, "test"),
        {"HALO_PROX": prox_d, "HALO_HYP": dist_d},
    )
    out = EstimateGrades(est, SearchRule(), ResourceParams()).execute(
        split, eda, fitted(eda), None, (soft,)
    )  # type: ignore[arg-type]
    prox = out.result.domain_index == ALL_DOMAINS.index("HALO_PROX")
    assert prox.any()
    request = next(r for r in est["ok"].requests if r.domain == "HALO_PROX" and r.element == "cu")
    assert len(request.sample_xyz) == 120 + 3  # its own and the shared distal composites
    assert len(request.centroids) == int(prox.sum())
