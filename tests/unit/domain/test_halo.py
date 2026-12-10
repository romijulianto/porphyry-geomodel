"""Proximal-halo sub-domain (spec 004 AC70)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import (
    ALL_DOMAINS,
    MAIN_DOMAINS,
    block_domain_index,
    model_domain_index,
)
from porphyry_geomodel.domain.halo import choose_halo_distance, distance_profile, trend


def test_the_proximal_halo_is_a_main_estimation_domain_split_from_the_halo() -> None:
    assert "HALO_PROX" in MAIN_DOMAINS
    lith = np.array([1, 1, 2, 3], dtype=np.int8)  # VCL, VCL, POR, DYK
    weath = np.array([3, 3, 3, 3], dtype=np.int8)  # hypogene
    proximal = np.array([True, False, True, True])
    got = block_domain_index(lith, weath, proximal)
    names = [ALL_DOMAINS[i] for i in got]
    # only the halo is split: the stock and the dyke keep their domain
    assert names == ["HALO_PROX", "HALO_HYP", "POR_HYP", "WASTE"]
    d = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 4, 1, 1)
    blocks = BlockModel(d, lith, weath, extra={"halo_prox": proximal.astype(float)})
    assert model_domain_index(blocks).tolist() == got.tolist()
    plain = BlockModel(d, lith, weath)
    assert ALL_DOMAINS[int(model_domain_index(plain)[0])] == "HALO_HYP"


def test_the_halo_distance_is_where_the_grade_has_fallen_most_of_the_way_to_the_distal_mean() -> (
    None
):
    distance = np.arange(0.0, 300.0, 1.0)
    grade = 0.02 + 0.16 * np.exp(-distance / 40.0)  # 0.18 at the contact, 0.02 far away
    profile = distance_profile(distance, grade, bin_m=10.0, max_m=300.0)
    chosen = choose_halo_distance(profile, fraction=0.25, min_count=5)
    # a quarter of the way from the distal mean to the first bin is first reached in 60-70 m
    assert chosen.distance_m == pytest.approx(60.0)
    assert chosen.near_mean > chosen.threshold > chosen.distal_mean
    assert "60 m" in chosen.reason


def test_trend_is_the_ratio_of_the_end_means_and_the_slope_per_100_m() -> None:
    distance = np.arange(0.0, 100.0, 1.0)
    grade = 0.2 - 0.001 * distance  # 0.1 % per 100 m
    t = trend(distance, grade, 0.0, 100.0, bin_m=10.0)
    assert t.slope_per_100m == pytest.approx(-0.1, rel=1e-6)
    assert t.end_ratio == pytest.approx((0.2 - 0.0045) / (0.2 - 0.0945), rel=1e-3)
    assert t.n == 100
