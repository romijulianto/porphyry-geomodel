"""Triangulated surfaces in the mine grid, the common currency of every exchange format."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class SurfaceMesh:
    """A named triangulated surface: ``vertices`` (n, 3) in mine-grid metres, ``faces`` (m, 3)."""

    name: str
    vertices: NDArray[np.float64]
    faces: NDArray[np.int64]

    def __post_init__(self) -> None:
        """Validate shapes and vertex references."""
        v, f = np.asarray(self.vertices), np.asarray(self.faces)
        if v.ndim != 2 or v.shape[1] != 3:
            raise ValueError("vertices must have shape (n, 3)")
        if f.ndim != 2 or f.shape[1] != 3:
            raise ValueError("faces must have shape (m, 3)")
        if f.size and (f.min() < 0 or f.max() >= len(v)):
            raise ValueError("faces refer to missing vertices")

    @property
    def n_vertices(self) -> int:
        """Number of vertices."""
        return int(self.vertices.shape[0])

    @property
    def n_faces(self) -> int:
        """Number of triangles."""
        return int(self.faces.shape[0])

    def area(self) -> float:
        """Total triangle area in square metres (3D)."""
        if not self.n_faces:
            return 0.0
        a, b, c = (self.vertices[self.faces[:, k]] for k in range(3))
        return float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())

    def bounds(self) -> NDArray[np.float64]:
        """Axis-aligned bounds as ``[[xmin, ymin, zmin], [xmax, ymax, zmax]]``."""
        return np.vstack([self.vertices.min(axis=0), self.vertices.max(axis=0)])

    def select_faces(self, keep: NDArray[np.bool_]) -> "SurfaceMesh":
        """Mesh of the faces where ``keep`` is true, with unused vertices removed."""
        return SurfaceMesh(self.name, self.vertices, self.faces[keep]).compacted()

    def face_centroids(self) -> NDArray[np.float64]:
        """Centroid of every triangle, ``(m, 3)``."""
        return np.asarray(self.vertices[self.faces].mean(axis=1))

    def compacted(self) -> "SurfaceMesh":
        """Copy without vertices that no face uses (indices renumbered)."""
        used, inverse = np.unique(self.faces, return_inverse=True)
        return SurfaceMesh(self.name, self.vertices[used], inverse.reshape(self.faces.shape))


def grid_mesh(
    name: str, xs: NDArray[np.float64], ys: NDArray[np.float64], z: NDArray[np.float64]
) -> SurfaceMesh:
    """Triangulate a height field ``z[iy, ix]`` over a regular x/y grid (two triangles per cell)."""
    nx, ny = len(xs), len(ys)
    gx, gy = np.meshgrid(xs, ys)
    vertices = np.column_stack([gx.ravel(), gy.ravel(), z.ravel()])
    idx = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    faces = np.vstack(
        [
            np.column_stack([a.ravel(), b.ravel(), d.ravel()]),
            np.column_stack([a.ravel(), d.ravel(), c.ravel()]),
        ]
    )
    return SurfaceMesh(name, vertices, faces.astype(np.int64))
