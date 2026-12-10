"""Shared helpers of the exchange adapters (coordinate formatting, bundle assembly, names)."""

import re

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh

#: Coordinates are written with six decimals (0.5 micrometre rounding), well inside the
#: 1e-6 m round-trip tolerance of AC20 and far below survey precision.
DECIMALS = 6
EMPTY_DATABASE = DrillholeDatabase((), (), (), ())


def fmt(value: float) -> str:
    """Fixed six-decimal text of a coordinate."""
    return f"{value:.{DECIMALS}f}"


def safe_name(name: str) -> str:
    """File- and layer-safe version of a name."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "unnamed"


def bundle_of(
    traces: list[HoleTrace] | tuple[HoleTrace, ...] = (),
    surfaces: list[SurfaceMesh] | tuple[SurfaceMesh, ...] = (),
    blocks: object = None,
    project: str = "bukit-hijau",
) -> InteropBundle:
    """A bundle holding only geometry (what a geometry-only format can give back)."""
    from porphyry_geomodel.domain.blocks import BlockModel

    return InteropBundle(
        EMPTY_DATABASE,
        tuple(traces),
        tuple(surfaces),
        blocks if isinstance(blocks, BlockModel) else None,
        project,
    )


def mesh_from_triangles(name: str, triangles: NDArray[np.float64]) -> SurfaceMesh:
    """Mesh from per-face corner coordinates ``(m, 3, 3)``; identical corners are merged."""
    flat = triangles.reshape(-1, 3)
    keys = np.round(flat, DECIMALS + 1)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(np.argsort(first))  # renumber by first appearance
    return SurfaceMesh(
        name,
        flat[np.sort(first)],
        order[inverse.reshape(-1)].reshape(-1, 3).astype(np.int64),
    )


def face_corners(mesh: SurfaceMesh) -> NDArray[np.float64]:
    """Per-face corner coordinates ``(m, 3, 3)`` (the order-independent description)."""
    return mesh.vertices[mesh.faces]
