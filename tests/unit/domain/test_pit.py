"""RPEEE pit shell: block economics, slope precedence and the closure it must respect."""

import numpy as np
import pytest

from porphyry_geomodel.domain.pit import (
    MetallurgicalRecovery,
    PitEconomics,
    block_value,
    is_closed,
    nsr_per_tonne,
    precedence_arcs,
)


def test_nsr_uses_the_recovery_of_each_metallurgical_domain() -> None:
    econ = PitEconomics(
        payable=1.0,
        recoveries={
            "hypogene": MetallurgicalRecovery(0.9, 0.7),
            "oxide": MetallurgicalRecovery(0.0, 0.0),
        },
    )
    cu = np.array([1.0, 1.0])
    au = np.array([1.0, 1.0])
    nsr = nsr_per_tonne(cu, au, np.array(["hypogene", "oxide"]), econ)
    expected = 0.01 * 0.9 * econ.cu_usd_per_t + 0.7 * econ.au_usd_per_oz / 31.1034768
    assert nsr[0] == pytest.approx(expected)
    assert nsr[1] == 0.0  # oxide: no flotation recovery
    assert econ.cutoff_nsr == econ.processing_usd_per_t + econ.ga_usd_per_t


def test_block_value_processes_only_above_the_marginal_cut_off() -> None:
    econ = PitEconomics(mining_usd_per_t=2.0, processing_usd_per_t=8.0, ga_usd_per_t=1.0)
    value = block_value(np.array([100.0, 100.0, 0.0]), np.array([20.0, 5.0, 50.0]), econ)
    assert value.tolist() == [100.0 * (20.0 - 11.0), -200.0, 0.0]


def test_precedence_at_45_degrees_on_flat_blocks_spans_several_benches() -> None:
    arcs = precedence_arcs((5, 5, 6), (30.0, 30.0, 10.0), 45.0)
    shape = (5, 5, 6)

    def index(ix: int, iy: int, iz: int) -> int:
        return ix + shape[0] * (iy + shape[1] * iz)

    child, parent = arcs
    below = index(2, 2, 0)
    above = set(parent[child == below].tolist())
    assert index(2, 2, 1) in above  # straight up, one bench
    assert index(3, 2, 3) in above  # one block across, three benches up (30 m at 45 degrees)
    assert index(3, 2, 1) not in above  # too steep: 30 m across for 10 m up


def test_is_closed_detects_a_missing_overlying_block() -> None:
    arcs = (np.array([0]), np.array([1]))  # block 0 needs block 1
    assert is_closed(np.array([True, True]), arcs)
    assert not is_closed(np.array([True, False]), arcs)
