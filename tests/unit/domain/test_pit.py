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


# --- spec 005 AC85: cells that cannot be mined ---------------------------------------------------

from itertools import product  # noqa: E402

from porphyry_geomodel.domain.pit import forbid, forbidden_cells  # noqa: E402

# A vertical section of 5 x 1 x 3 cells of 10 m at 45 degrees: each cell needs the three cells
# above it (left, straight up, right). Index ix + 5 iz; iz = 0 is the bottom bench.
SECTION = (5, 1, 3)


def _cell(ix: int, iz: int) -> int:
    return ix + 5 * iz


def _best_closure(values: np.ndarray, arcs: tuple[np.ndarray, np.ndarray]) -> set[int]:
    """Maximum-value closure by enumeration (15 cells: 32768 subsets)."""
    best, best_set = 0.0, set[int]()
    for sel in product((False, True), repeat=len(values)):
        chosen = np.array(sel)
        if not is_closed(chosen, arcs):
            continue
        value = float(values[chosen].sum())
        if value > best + 1e-9:
            best, best_set = value, set(np.flatnonzero(chosen).tolist())
    return best_set


def _two_ore_cells() -> np.ndarray:
    values = np.full(15, -1.0)
    values[_cell(1, 0)] = 20.0  # ore under the left half
    values[_cell(3, 0)] = 20.0  # ore under the right half
    return values


def test_without_constraints_both_ore_cells_are_mined_with_their_cones() -> None:
    arcs = precedence_arcs(SECTION, (10.0, 10.0, 10.0), 45.0)
    pit = _best_closure(_two_ore_cells(), arcs)
    assert pit == {_cell(1, 0), _cell(3, 0), *(_cell(i, 1) for i in range(5)),
                   *(_cell(i, 2) for i in range(5))}  # fmt: skip


def test_a_forbidden_cell_drops_out_with_every_cell_that_needs_it() -> None:
    arcs = precedence_arcs(SECTION, (10.0, 10.0, 10.0), 45.0)
    forbidden = np.zeros(15, dtype=bool)
    forbidden[_cell(4, 2)] = True  # top right corner: the right ore cell needs it through (4, 1)
    pit = _best_closure(forbid(_two_ore_cells(), forbidden), arcs)
    # the right ore cell and the bench cell above it that needs the corner are gone; the left
    # ore cell and its own cone, which never needed the corner, stay
    assert pit == {_cell(1, 0), _cell(0, 1), _cell(1, 1), _cell(2, 1),
                   _cell(0, 2), _cell(1, 2), _cell(2, 2), _cell(3, 2)}  # fmt: skip
    assert _cell(4, 2) not in pit


def test_a_forbidden_cell_costs_more_than_every_gain_together() -> None:
    values = _two_ore_cells()
    forbidden = np.zeros(15, dtype=bool)
    forbidden[_cell(2, 2)] = True  # both ore cells need the top centre cell
    priced = forbid(values, forbidden)
    assert priced[_cell(2, 2)] < -values[values > 0].sum()
    np.testing.assert_array_equal(priced[~forbidden], values[~forbidden])
    arcs = precedence_arcs(SECTION, (10.0, 10.0, 10.0), 45.0)
    assert _best_closure(priced, arcs) == set()  # nothing can be mined any more


def test_a_forbidden_column_covers_its_ground_cells_and_no_air() -> None:
    # plan 2 x 1 columns, 3 benches; the top bench of column 0 is air
    ground = np.array([True, True, True, True, False, True])  # index ix + 2 iz
    plan = np.array([True, False])
    cells = forbidden_cells(plan, (2, 1, 3), ground)
    assert cells.tolist() == [True, False, True, False, False, False]
