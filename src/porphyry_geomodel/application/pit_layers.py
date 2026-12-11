"""Use case: the pit shells of the resource report as GeoPackage layers (spec 005 AC86).

- ``bm_pit_shell_pl``: one plan footprint (MultiPolygon, project UTM) per shell, unconstrained
  and constrained, with its geodesic area and its overlap in hectares with every constraint
  layer, applied or not: the numbers PostGIS recomputes in ``v_pit_shell_overlap``;
- ``bm_pit_floor_pl3d``: the stepped floor of each shell, one 3D square per plan column at the
  bottom of its lowest bench of rock (Z = elevation). It draws the shell in 3D; it is not a pit
  design.

The footprint of a shell is the set of plan columns with rock in it: air cells above the
topography do not widen it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_model import ELEVATION_DATUM, LayerData, wkt_polygon_z
from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    ConstraintZone,
    PitGridGeometry,
    PlanCells,
)
from porphyry_geomodel.domain.crs import MineGridTransform

Mask = NDArray[np.bool_]

#: overlap field of the shell layer -> constraint key
OVERLAP_FIELDS: dict[str, str] = {
    "outside_permit_ha": "permit",
    "protection_forest_ha": "protection_forest",
    "river_buffer_ha": "river_buffer",
    "neighbour_permit_ha": "neighbour_permit",
}
LABELS = {
    UNCONSTRAINED: "Unconstrained shell (ADR-0010)",
    CONSTRAINED: "Constrained shell (ADR-0027)",
}


@dataclass(frozen=True)
class PitShellMasks:
    """The pit grid and the cell masks of the shells, with the constraint keys applied."""

    grid: PitGridGeometry
    shells: Mapping[str, Mask]
    order: tuple[str, ...] = ()


class PitShellSource(Protocol):
    """The shells written by the resource report, or ``None`` before it has run."""

    def load(self) -> PitShellMasks | None:
        """Read the grid and the masks."""
        ...


class FootprintGeometry(Protocol):
    """Plan footprints of pit columns and their geodesic measures (project UTM)."""

    def footprint(self, plan: Mask, cells: PlanCells) -> str:
        """MultiPolygon WKT in project UTM of the union of the flagged columns."""
        ...

    def area_ha(self, wkt: str) -> float:
        """Geodesic area of a footprint, hectares."""
        ...

    def overlap_ha(self, wkt: str, zone: ConstraintZone) -> float:
        """Hectares of the footprint inside a zone (``inside``) or outside it (``outside``)."""
        ...


@dataclass
class BuildPitShellLayers:
    """Build the shell footprint and floor layers."""

    source: PitShellSource
    geometry: FootprintGeometry
    zones: Sequence[ConstraintZone]
    transform: MineGridTransform
    utm_epsg: int
    _fields: dict[str, ConstraintZone] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Every overlap field needs its constraint zone."""
        by_key = {z.key: z for z in self.zones}
        missing = sorted(k for k in OVERLAP_FIELDS.values() if k not in by_key)
        if missing:
            raise ValueError(f"no constraint zone for {missing}")
        self._fields = {f: by_key[k] for f, k in OVERLAP_FIELDS.items()}

    def execute(self) -> list[LayerData]:
        """The two layers; none when the resource report has not written its shells."""
        masks = self.source.load()
        if masks is None:
            return []
        ids = [UNCONSTRAINED, CONSTRAINED] if masks.order else [UNCONSTRAINED]
        g = masks.grid
        nx, ny, nz = g.shape
        rock = g.ground.reshape(nz, ny * nx)
        shells: dict[str, list[object]] = {
            "shell_id": [], "label": [], "constraints_applied": [], "n_columns": [],
            "area_ha": [], "floor_elev_m": [], **{f: [] for f in OVERLAP_FIELDS},
        }  # fmt: skip
        footprints: list[str] = []
        floors: dict[str, list[object]] = {"shell_id": [], "column_no": [], "floor_elev_m": []}
        squares: list[str] = []
        for shell_id in ids:
            taken = masks.shells[shell_id].reshape(nz, ny * nx) & rock
            plan = taken.any(axis=0)
            if not plan.any():
                continue
            columns = np.flatnonzero(plan)
            lowest = taken[:, columns].argmax(axis=0)  # first bench from the bottom with rock
            floor = self.transform.rl_to_elevation(g.origin[2] + lowest * g.size[2])
            wkt = self.geometry.footprint(plan, g.plan)
            footprints.append(wkt)
            shells["shell_id"].append(shell_id)
            shells["label"].append(LABELS[shell_id])
            shells["constraints_applied"].append(
                ";".join(masks.order) if shell_id == CONSTRAINED else ""
            )
            shells["n_columns"].append(int(columns.size))
            shells["area_ha"].append(round(self.geometry.area_ha(wkt), 3))
            shells["floor_elev_m"].append(round(float(floor.min()), 2))
            for name, zone in self._fields.items():
                shells[name].append(round(self.geometry.overlap_ha(wkt, zone), 3))
            for column, z in zip(columns.tolist(), floor.tolist(), strict=True):
                floors["shell_id"].append(shell_id)
                floors["column_no"].append(column + 1)
                floors["floor_elev_m"].append(round(z, 2))
                squares.append(self._square(g.plan, column, z))
        return [
            LayerData(
                name="bm_pit_shell_pl",
                geometry_type="MultiPolygon",
                epsg=self.utm_epsg,
                title=(
                    "Plan footprint of the illustrative RPEEE pit shells, unconstrained and "
                    "constrained by the permit, protection forest, river buffer and neighbouring "
                    "IUP (synthetic; not a pit design)"
                ),
                columns=shells,
                geometries=footprints,
            ),
            LayerData(
                name="bm_pit_floor_pl3d",
                geometry_type="Polygon Z",
                epsg=self.utm_epsg,
                vertical_datum=ELEVATION_DATUM,
                title=(
                    "Stepped floor of the illustrative pit shells: one square per pit column at "
                    "the bottom of its lowest bench (synthetic; not a pit design)"
                ),
                columns=floors,
                geometries=squares,
            ),
        ]

    def _square(self, plan: PlanCells, column: int, elevation: float) -> str:
        iy, ix = divmod(column, plan.nx)
        x0, y0 = plan.x0 + ix * plan.dx, plan.y0 + iy * plan.dy
        x = np.array([x0, x0 + plan.dx, x0 + plan.dx, x0])
        y = np.array([y0, y0, y0 + plan.dy, y0 + plan.dy])
        e, n = self.transform.to_utm(x, y)
        return wkt_polygon_z([(float(a), float(b), elevation) for a, b in zip(e, n, strict=True)])
