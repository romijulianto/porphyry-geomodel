"""Spec 005 AC86: pit-shell footprints in project UTM and the shells read back from the report."""

from pathlib import Path

import numpy as np
import pytest
import shapely

from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    ConstraintZone,
    PlanCells,
)
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.estimation.pit_shell_writer import write_pit_shells
from porphyry_geomodel.infrastructure.pit_shells import NpzPitShellSource, ShapelyFootprintGeometry
from tests.unit.application.test_pit_constraint_report import COLUMN_4, _report

CELLS = PlanCells(0.0, 0.0, 10.0, 10.0, 5, 2)
FLAT = MineGridTransform(0.0, 0.0, 1000.0, 2000.0, rotation_deg=0.0, rl_offset=1000.0)
TURNED = MineGridTransform(0.0, 0.0, 1000.0, 2000.0, rotation_deg=90.0, rl_offset=1000.0)


def planar_ha(geom: shapely.Geometry) -> float:
    return float(shapely.area(geom)) / 1e4


def _rect(e0: float, n0: float, e1: float, n1: float) -> tuple[tuple[float, float], ...]:
    return ((e0, n0), (e0, n1), (e1, n1), (e1, n0))


def test_the_footprint_is_the_union_of_the_columns_in_utm() -> None:
    plan = np.zeros(10, dtype=bool)
    plan[[1, 2, 9]] = True  # two touching columns on the first row, one apart on the second
    geometry = ShapelyFootprintGeometry(FLAT, planar_ha)
    wkt = geometry.footprint(plan, CELLS)
    shape = shapely.from_wkt(wkt)
    assert shape.geom_type == "MultiPolygon"
    assert len(shape.geoms) == 2
    assert shape.bounds == pytest.approx((1010.0, 2000.0, 1050.0, 2020.0))
    assert geometry.area_ha(wkt) == pytest.approx(0.03)


def test_the_footprint_follows_the_mine_grid_rotation() -> None:
    plan = np.zeros(10, dtype=bool)
    plan[0] = True
    shape = shapely.from_wkt(ShapelyFootprintGeometry(TURNED, planar_ha).footprint(plan, CELLS))
    expected = TURNED.to_utm(np.array([0.0, 10.0]), np.array([0.0, 10.0]))
    lo_e, hi_e = sorted(expected[0])
    lo_n, hi_n = sorted(expected[1])
    assert shape.bounds == pytest.approx((lo_e, lo_n, hi_e, hi_n))


def test_overlap_inside_a_zone_and_outside_the_permit() -> None:
    plan = np.zeros(10, dtype=bool)
    plan[[0, 1, 2]] = True  # UTM 1000..1030 x 2000..2010
    geometry = ShapelyFootprintGeometry(FLAT, planar_ha)
    wkt = geometry.footprint(plan, CELLS)
    forest = ConstraintZone("protection_forest", "F", "b", "inside",
                            (_rect(1025.0, 1990.0, 1040.0, 2030.0),))  # fmt: skip
    permit = ConstraintZone("permit", "P", "b", "outside", (_rect(1000.0, 1990.0, 1022.0, 2030.0),))
    assert geometry.overlap_ha(wkt, forest) == pytest.approx(50.0 / 1e4)
    assert geometry.overlap_ha(wkt, permit) == pytest.approx(80.0 / 1e4)


def test_the_shells_are_read_back_from_the_report_files(tmp_path: Path) -> None:
    assert NpzPitShellSource(tmp_path / "pit_shells.npz").load() is None
    _, result = _report({"permit": COLUMN_4})
    shells = result.shells  # type: ignore[attr-defined]
    write_pit_shells(tmp_path, shells)
    masks = NpzPitShellSource(tmp_path / "pit_shells.npz").load()
    assert masks is not None
    assert masks.order == ("permit",)
    assert masks.grid.shape == shells.grid.shape
    assert masks.grid.origin == shells.grid.origin
    assert np.array_equal(masks.grid.ground, shells.grid.ground)
    assert np.array_equal(masks.shells[UNCONSTRAINED], shells.unconstrained.cells)
    assert np.array_equal(masks.shells[CONSTRAINED], shells.constrained.cells)
