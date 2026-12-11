"""Spec 005 AC85: the GIS constraints rasterised on the plan of the pit grid (mine grid)."""

import numpy as np

from porphyry_geomodel.application.pit_constraints import ConstraintZone, PlanCells
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.pit_shells import ShapelyPitConstraints

# five columns of 10 m along mine x, one row; mine (0, 0) is UTM (1000, 2000), no rotation
CELLS = PlanCells(0.0, 0.0, 10.0, 10.0, 5, 1)
FLAT = MineGridTransform(0.0, 0.0, 1000.0, 2000.0, rotation_deg=0.0, rl_offset=1000.0)


def _rect(e0: float, n0: float, e1: float, n1: float) -> tuple[tuple[float, float], ...]:
    return ((e0, n0), (e0, n1), (e1, n1), (e1, n0))


def test_a_column_that_overlaps_a_no_go_zone_at_all_is_forbidden() -> None:
    zone = ConstraintZone("protection_forest", "Forest", "test", "inside",
                          (_rect(1015.0, 1990.0, 1025.0, 2020.0),))  # fmt: skip
    (c,) = ShapelyPitConstraints([zone], FLAT).constraints(CELLS)
    assert c.key == "protection_forest"
    assert c.plan.tolist() == [False, True, True, False, False]


def test_a_zone_that_only_touches_a_column_edge_does_not_forbid_it() -> None:
    zone = ConstraintZone("river_buffer", "River", "test", "inside",
                          (_rect(1030.0, 1990.0, 1030.0 + 1e-9, 2020.0), _rect(1050.0, 1990.0, 1060.0, 2020.0)))  # fmt: skip
    (c,) = ShapelyPitConstraints([zone], FLAT).constraints(CELLS)
    assert not c.plan.any()


def test_a_column_not_wholly_inside_the_permit_is_forbidden() -> None:
    permit = ConstraintZone("permit", "Outside the permit", "test", "outside",
                            (_rect(1005.0, 1990.0, 1040.0, 2020.0),))  # fmt: skip
    (c,) = ShapelyPitConstraints([permit], FLAT).constraints(CELLS)
    assert c.plan.tolist() == [True, False, False, False, True]


def test_the_zones_are_brought_into_the_rotated_mine_grid() -> None:
    # mine north points to UTM azimuth 90: mine +x runs toward UTM south
    rotated = MineGridTransform(0.0, 0.0, 1000.0, 2000.0, rotation_deg=90.0, rl_offset=1000.0)
    e, n = rotated.to_utm(np.array([30.0, 40.0]), np.array([0.0, 10.0]))
    zone = ConstraintZone("neighbour_permit", "Neighbour", "test", "inside",
                          (_rect(float(e.min()), float(n.min()), float(e.max()), float(n.max())),))  # fmt: skip
    (c,) = ShapelyPitConstraints([zone], rotated).constraints(CELLS)
    assert c.plan.tolist() == [False, False, False, True, False]


def test_constraints_keep_the_stated_order() -> None:
    zones = [
        ConstraintZone(k, k, "test", "inside", (_rect(1000.0, 1990.0, 1001.0, 2020.0),))
        for k in ("permit", "protection_forest", "river_buffer", "neighbour_permit")
    ]
    keys = [c.key for c in ShapelyPitConstraints(zones, FLAT).constraints(CELLS)]
    assert keys == ["permit", "protection_forest", "river_buffer", "neighbour_permit"]
