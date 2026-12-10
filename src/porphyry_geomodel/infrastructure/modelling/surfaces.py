"""Surface meshes of the model: unit contacts, weathering bases and topography.

Contacts are iso-surfaces of the GemPy scalar fields on the coarse node grid (marching cubes in
VTK through pyvista); weathering bases and topography are height fields. Every mesh is clipped to
the ground (below topography) and to the neighbourhood of the drilling, because a contact far
from any data is extrapolation and should not be shown as if it were knowledge.
"""

import numpy as np
import pyvista as pv
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.mesh import SurfaceMesh, grid_mesh
from porphyry_geomodel.domain.structural import WEATHERING_CODES, StructuralInputs
from porphyry_geomodel.infrastructure.modelling.gempy_modeller import GempyGeologicalModel

Array = NDArray[np.float64]


def _image(axes: list[Array], values: Array) -> pv.ImageData:
    grid = pv.ImageData(
        dimensions=tuple(len(a) for a in axes),
        spacing=tuple(float(a[1] - a[0]) for a in axes),
        origin=tuple(float(a[0]) for a in axes),
    )
    grid.point_data["f"] = values.reshape(tuple(len(a) for a in axes)).ravel(order="F")
    return grid


def _to_mesh(name: str, poly: pv.PolyData) -> SurfaceMesh | None:
    if poly.n_points == 0:
        return None
    tri = poly.triangulate()
    faces = tri.faces.reshape(-1, 4)[:, 1:].astype(np.int64)
    return SurfaceMesh(name, np.asarray(tri.points, dtype=float), faces)


def _clip(
    mesh: SurfaceMesh | None, model: GempyGeologicalModel, tree: cKDTree, radius: float
) -> SurfaceMesh | None:
    if mesh is None or mesh.n_faces == 0:
        return None
    c = mesh.face_centroids()
    keep = (c[:, 2] <= model.topography_at(c[:, :2])) & (tree.query(c)[0] <= radius)
    return mesh.select_faces(keep) if keep.any() else None


class GempySurfaceExtractor:
    """``SurfaceExtractor`` for the GemPy model."""

    def __init__(self, grid_spacing_m: float = 20.0, base_radius_m: float = 200.0) -> None:
        """Height-field surfaces use ``grid_spacing_m``; bases and topography are shown within
        ``base_radius_m`` of the drilling."""
        self._spacing = grid_spacing_m
        self._base_radius = base_radius_m

    def extract(
        self,
        model: GempyGeologicalModel,  # type: ignore[override]
        definition: BlockModelDefinition,
        structural: StructuralInputs,
    ) -> tuple[SurfaceMesh, ...]:
        """All model surfaces in the mine grid."""
        axes, nodes, body, dyke = model.node_fields(definition)
        tree = cKDTree(structural.support_points)
        radius = model.support_radius_m
        out: list[SurfaceMesh | None] = []
        near = model.near_data(nodes)
        if body is not None:
            k = 0
            if model.has_stock:
                f = np.where(near, body[0], body[0].min() - 1.0)
                iso = model.body_isovalues[0][0]
                out.append(
                    _clip(
                        _to_mesh("stock_contact", _image(axes, f).contour([iso])),
                        model,
                        tree,
                        radius,
                    )
                )
                k = 1
            if model.has_host:
                iso = model.body_isovalues[k][0]
                out.append(
                    _clip(
                        _to_mesh("host_contact", _image(axes, body[k]).contour([iso])),
                        model,
                        tree,
                        radius,
                    )
                )
        if dyke is not None and model.dyke_isovalues is not None:
            low, high = model.dyke_isovalues[0], model.dyke_isovalues[-1]
            img = _image(axes, dyke[0])
            out.append(_clip(_to_mesh("dyke_wall_lower", img.contour([low])), model, tree, radius))
            out.append(_clip(_to_mesh("dyke_wall_upper", img.contour([high])), model, tree, radius))
        (x0, x1), (y0, y1), _ = definition.extent()
        xs = np.arange(x0, x1 + 1e-9, self._spacing)
        ys = np.arange(y0, y1 + 1e-9, self._spacing)
        gx, gy = np.meshgrid(xs, ys)
        xy = np.column_stack([gx.ravel(), gy.ravel()])
        topo = grid_mesh("topography", xs, ys, model.topography_at(xy).reshape(gx.shape))
        out.append(_clip_plan(topo, tree, self._base_radius))
        for zone in WEATHERING_CODES[:-1]:
            z = model.profile.base_elevation(zone, xy).reshape(gx.shape)
            out.append(
                _clip_plan(grid_mesh(f"base_{zone.lower()}", xs, ys, z), tree, self._base_radius)
            )
        return tuple(m for m in out if m is not None)


def _clip_plan(mesh: SurfaceMesh, tree: cKDTree, radius: float) -> SurfaceMesh | None:
    """Keep triangles within ``radius`` (3D) of the drilling."""
    keep = tree.query(mesh.face_centroids())[0] <= radius
    return mesh.select_faces(keep) if keep.any() else None
