"""Spec 005 AC86: the pit shells as GeoPackage layers (plan footprint and stepped floor).

A pit grid of 3 x 2 columns of 10 m and two benches from RL 1000. The unconstrained shell takes
columns 0 and 1 to the bottom bench and the top bench of column 2; the constrained shell takes
column 0 only. Column 5 has no rock: air cells inside a shell do not widen its footprint.
"""

import json
from collections.abc import Mapping

import numpy as np
import pytest

from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    ConstraintZone,
    PitGridGeometry,
    PlanCells,
)
from porphyry_geomodel.application.pit_layers import (
    OVERLAP_FIELDS,
    BuildPitShellLayers,
    PitShellMasks,
)
from porphyry_geomodel.domain.crs import MineGridTransform

FLAT = MineGridTransform(0.0, 0.0, 1000.0, 2000.0, rotation_deg=0.0, rl_offset=1000.0)
SHAPE = (3, 2, 2)
GROUND = np.array([True] * 5 + [False] + [True] * 5 + [False])


def _cells(columns_by_bench: Mapping[int, list[int]]) -> np.ndarray:
    mask = np.zeros(12, dtype=bool)
    for iz, columns in columns_by_bench.items():
        mask[[c + 6 * iz for c in columns]] = True
    return mask


MASKS = PitShellMasks(
    PitGridGeometry((0.0, 0.0, 1000.0), (10.0, 10.0, 10.0), SHAPE, GROUND),
    {
        UNCONSTRAINED: _cells({0: [0, 1], 1: [0, 1, 2, 5]}),
        CONSTRAINED: _cells({0: [0], 1: [0, 5]}),
    },
    ("permit", "protection_forest"),
)
ZONES = [
    ConstraintZone("permit", "Outside the permit", "b", "outside", (((0.0, 0.0),) * 3,)),
    ConstraintZone("protection_forest", "Protection forest", "b", "inside", (((1.0, 1.0),) * 3,)),
    ConstraintZone("river_buffer", "River buffer", "b", "inside", (((2.0, 2.0),) * 3,)),
    ConstraintZone("neighbour_permit", "Neighbouring IUP", "b", "inside", (((3.0, 3.0),) * 3,)),
]


class Source:
    def __init__(self, masks: PitShellMasks | None) -> None:
        self.masks = masks

    def load(self) -> PitShellMasks | None:
        return self.masks


class Geometry:
    """Footprints as text naming their columns; areas and overlaps from simple rules."""

    def __init__(self) -> None:
        self.plans: list[tuple[list[int], PlanCells]] = []

    def footprint(self, plan: np.ndarray, cells: PlanCells) -> str:
        columns = np.flatnonzero(plan).tolist()
        self.plans.append((columns, cells))
        return f"MULTIPOLYGON {columns}"

    def area_ha(self, wkt: str) -> float:
        return 0.01 * len(json.loads(wkt.removeprefix("MULTIPOLYGON ")))

    def overlap_ha(self, wkt: str, zone: ConstraintZone) -> float:
        return {"permit": 0.5, "protection_forest": 1.5, "river_buffer": 0.0}.get(zone.key, 2.5)


def _build(masks: PitShellMasks | None = MASKS) -> tuple[Geometry, list]:  # type: ignore[type-arg]
    geometry = Geometry()
    layers = BuildPitShellLayers(Source(masks), geometry, ZONES, FLAT, 9490).execute()
    return geometry, layers


def test_the_footprint_is_the_columns_with_rock_in_the_shell() -> None:
    geometry, layers = _build()
    assert [p[0] for p in geometry.plans] == [[0, 1, 2], [0]]
    assert geometry.plans[0][1] == PlanCells(0.0, 0.0, 10.0, 10.0, 3, 2)
    shell = next(x for x in layers if x.name == "bm_pit_shell_pl")
    assert shell.geometry_type == "MultiPolygon"
    assert shell.epsg == 9490
    assert shell.columns["shell_id"] == [UNCONSTRAINED, CONSTRAINED]
    assert shell.columns["constraints_applied"] == ["", "permit;protection_forest"]
    assert shell.columns["n_columns"] == [3, 1]
    assert shell.columns["area_ha"] == [pytest.approx(0.03), pytest.approx(0.01)]
    # the floor is the bottom of the lowest bench of rock in the shell: RL 1000, elevation 0
    assert shell.columns["floor_elev_m"] == [pytest.approx(0.0), pytest.approx(0.0)]


def test_the_overlap_with_every_constraint_layer_is_measured_applied_or_not() -> None:
    _, layers = _build()
    shell = next(x for x in layers if x.name == "bm_pit_shell_pl")
    assert set(OVERLAP_FIELDS) == {
        "outside_permit_ha",
        "protection_forest_ha",
        "river_buffer_ha",
        "neighbour_permit_ha",
    }
    assert shell.columns["outside_permit_ha"] == [0.5, 0.5]
    assert shell.columns["protection_forest_ha"] == [1.5, 1.5]
    assert shell.columns["river_buffer_ha"] == [0.0, 0.0]
    assert shell.columns["neighbour_permit_ha"] == [2.5, 2.5]


def test_the_floor_layer_is_one_3d_square_per_column_at_its_floor_elevation() -> None:
    _, layers = _build()
    floor = next(x for x in layers if x.name == "bm_pit_floor_pl3d")
    assert floor.geometry_type == "Polygon Z"
    assert floor.columns["shell_id"] == [UNCONSTRAINED] * 3 + [CONSTRAINED]
    assert floor.columns["column_no"] == [1, 2, 3, 1]
    # column 2 holds rock in the top bench only: its floor is RL 1010, elevation 10 m
    assert floor.columns["floor_elev_m"] == [0.0, 0.0, 10.0, 0.0]
    first = floor.geometries[0]  # type: ignore[index]
    assert first.startswith("POLYGON Z ((1000.0000 2000.0000 0.0000")


def test_an_empty_shell_has_no_feature_and_no_masks_no_layer() -> None:
    empty = PitShellMasks(MASKS.grid, {UNCONSTRAINED: MASKS.shells[UNCONSTRAINED],
                                       CONSTRAINED: np.zeros(12, dtype=bool)}, ("permit",))  # fmt: skip
    _, layers = _build(empty)
    shell = next(x for x in layers if x.name == "bm_pit_shell_pl")
    assert shell.columns["shell_id"] == [UNCONSTRAINED]
    assert _build(None)[1] == []
