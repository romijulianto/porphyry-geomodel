"""Spec 005 AC85: the statement inside a pit shell constrained by the GIS layers.

A vertical section of 5 x 1 x 3 blocks of 10 m, with 10 m pit cells: ore (1 % Cu, Indicated) in
the bottom bench under columns 1 and 3, waste everywhere else. At 45 degrees each cell needs the
three cells above it, so the left ore needs columns 0-2 and the right ore columns 2-4.
"""

from collections.abc import Sequence

import numpy as np
import pytest

from porphyry_geomodel.application.estimation_models import ResourceParams
from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    PitConstraint,
    PlanCells,
)
from porphyry_geomodel.application.report_resources import ReportResources
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.infrastructure.estimation.pit_solver import MaxFlowClosureSolver

PARAMS = ResourceParams(pit_cell_m=(10.0, 10.0, 10.0))
COLUMN_2 = [False, False, True, False, False]
COLUMN_4 = [False, False, False, False, True]
NONE = [False] * 5


def section_blocks() -> BlockModel:
    d = BlockModelDefinition(0.0, 0.0, 1000.0, 10.0, 10.0, 10.0, 5, 1, 3)
    n = d.n_blocks
    cu = np.zeros(n)
    cu[[1, 3]] = 1.0
    extra = {
        "cu_ok": cu,
        "au_ok": np.zeros(n),
        "class_code": np.full(n, 2.0),  # Indicated
        "est_domain": np.full(n, float(ALL_DOMAINS.index("POR_HYP"))),
    }
    return BlockModel(d, np.full(n, 2, np.int8), np.full(n, 3, np.int8), extra=extra)


class Store:
    def load(self) -> BlockModel:
        return section_blocks()


class Constraints:
    def __init__(self, masks: dict[str, list[bool]]) -> None:
        self.masks = masks
        self.cells: PlanCells | None = None

    def constraints(self, cells: PlanCells) -> Sequence[PitConstraint]:
        self.cells = cells
        return [
            PitConstraint(k, k.replace("_", " ").title(), "test", np.array(m))
            for k, m in self.masks.items()
        ]


def _report(masks: dict[str, list[bool]]) -> tuple[Constraints, object]:
    source = Constraints(masks)
    result = ReportResources(Store(), PARAMS, None, MaxFlowClosureSolver(), source).execute()
    return source, result


def test_the_statement_is_reported_inside_the_constrained_shell() -> None:
    source, result = _report({"permit": COLUMN_4})
    assert source.cells == PlanCells(0.0, 0.0, 10.0, 10.0, 5, 1)
    shells = result.shells  # type: ignore[attr-defined]
    one_ore_block = shells.unconstrained.ore_tonnes / 2.0
    assert one_ore_block > 0
    # the right ore needs column 4 one bench up: it leaves the shell, the left ore stays
    assert shells.constrained.ore_tonnes == pytest.approx(one_ore_block)
    assert result.pit.ore_tonnes == pytest.approx(one_ore_block)  # type: ignore[attr-defined]
    total = next(
        r
        for r in result.statement  # type: ignore[attr-defined]
        if r.met_domain == "All" and r.resource_class == "Total"
    )
    assert total.tonnes == pytest.approx(one_ore_block)
    assert shells.constrained.cu_t == pytest.approx(one_ore_block * 0.01)


def test_shells_side_by_side_and_the_loss_of_each_constraint_alone_and_cumulatively() -> None:
    _, result = _report({"permit": COLUMN_4, "protection_forest": COLUMN_2, "river": NONE})
    shells = result.shells  # type: ignore[attr-defined]
    ids = [s.shell_id for s in shells.shells]
    assert ids == [
        UNCONSTRAINED,
        "ONLY_PERMIT",
        "ONLY_PROTECTION_FOREST",
        "ONLY_RIVER",
        "UPTO_PROTECTION_FOREST",
        CONSTRAINED,
    ]
    block = shells.unconstrained.ore_tonnes / 2.0
    # alone: the permit takes the right ore, the forest over column 2 takes both, the river none
    assert shells.loss("permit", "alone").ore_tonnes == pytest.approx(block)
    assert shells.loss("protection_forest", "alone").ore_tonnes == pytest.approx(2 * block)
    assert shells.loss("river", "alone").ore_tonnes == pytest.approx(0.0)
    # cumulatively, in the stated order, the forest only adds the left ore
    assert shells.loss("permit", "cumulative").ore_tonnes == pytest.approx(block)
    assert shells.loss("protection_forest", "cumulative").ore_tonnes == pytest.approx(block)
    assert shells.loss("river", "cumulative").ore_tonnes == pytest.approx(0.0)
    cumulative = [x for x in shells.losses if x.step == "cumulative"]
    for field in ("total_tonnes", "ore_tonnes", "cu_t", "value_usd"):
        lost = sum(getattr(x, field) for x in cumulative)
        expected = getattr(shells.unconstrained, field) - getattr(shells.constrained, field)
        assert lost == pytest.approx(expected), field
    assert shells.constrained.ore_tonnes == 0.0
    assert shells.loss("permit", "alone").columns == 1  # rock under one plan column


def test_without_a_constraint_source_the_shell_is_the_unconstrained_one() -> None:
    result = ReportResources(Store(), PARAMS, None, MaxFlowClosureSolver()).execute()
    shells = result.shells
    assert shells is not None
    assert [s.shell_id for s in shells.shells] == [UNCONSTRAINED]
    assert shells.constrained is shells.unconstrained
    assert result.pit is not None
    assert result.pit.ore_tonnes == pytest.approx(shells.unconstrained.ore_tonnes)
