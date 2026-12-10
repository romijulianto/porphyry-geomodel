"""Data exchanged with other 3D packages: traces, surfaces, block model, footprints."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.mesh import SurfaceMesh


@dataclass(frozen=True)
class HoleTrace:
    """A drillhole path as a polyline: ``depths`` (n,) along hole and ``xyz`` (n, 3) mine grid."""

    hole_id: str
    depths: NDArray[np.float64]
    xyz: NDArray[np.float64]


def sample_trace(
    hole_id: str, trace: DesurveyedTrace, max_depth: float, step: float = 10.0
) -> HoleTrace:
    """Polyline of a desurveyed hole every ``step`` metres, always including the hole bottom."""
    depths = np.unique(np.r_[np.arange(0.0, max_depth, step), max_depth])
    return HoleTrace(hole_id, depths, trace.positions_at(depths))


@dataclass(frozen=True)
class InteropBundle:
    """Everything one export or one view needs, all in mine-grid coordinates."""

    database: DrillholeDatabase
    traces: tuple[HoleTrace, ...] = ()
    surfaces: tuple[SurfaceMesh, ...] = ()
    blocks: BlockModel | None = None
    project: str = "bukit-hijau"
    section_lines: tuple[tuple[str, NDArray[np.float64]], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SurfaceFootprint:
    """2D products of a surface: the plan footprint and elevation contours (mine grid)."""

    name: str
    footprint: tuple[NDArray[np.float64], ...]  # polygon rings (n, 2), closed
    contours: tuple[tuple[float, tuple[NDArray[np.float64], ...]], ...]  # (elevation, polylines)
    area_m2: float = 0.0
