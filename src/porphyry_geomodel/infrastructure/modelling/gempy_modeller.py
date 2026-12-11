"""GemPy implicit structural model (``StructuralModeller``).

Geological series, youngest first, each its own scalar field:

1. ``dyke``  - two conformable elements (wall above, dyke between): a planar slab, so one
   monotone field crosses both walls and no closed-body extrapolation is needed;
2. ``stock`` - the diorite porphyry, a closed body: interface points on its contact and
   orientations pointing inward;
3. ``host``  - the base of the volcaniclastic unit over andesite basement.

The dyke and the stock/host are computed as two GemPy models and combined with the dyke winning
(latest erosive series), because a slab field and a closed-body field would otherwise compete
inside one series. GemPy's numpy backend is used throughout (no GPU, no extra dependencies).

Fields are classified by the isovalues GemPy reports for each element, which reproduces its
erosion logic. For the block grid the fields are evaluated at coarse nodes and interpolated
trilinearly (the fields are smooth), which is orders of magnitude cheaper than evaluating every
block and keeps the contacts to within a fraction of the node spacing.
"""

import contextlib
import io
import warnings
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import RegularGridInterpolator
from scipy.spatial import cKDTree

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, StructuralInputs, SurfaceData
from porphyry_geomodel.infrastructure.modelling.weathering import WeatheringProfile

Array = NDArray[np.float64]
_AND, _VCL, _POR, _DYK = (LITHOLOGY_CODES.index(c) for c in LITHOLOGY_CODES)
_CHUNK = 20000


def _gempy() -> Any:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        import gempy as gp
    return gp


def _element(gp: Any, sd: SurfaceData, color: str) -> Any:
    points = gp.data.SurfacePointsTable.from_arrays(
        x=sd.points[:, 0], y=sd.points[:, 1], z=sd.points[:, 2], names=sd.name
    )
    o = sd.orientations
    orientations = gp.data.OrientationsTable.from_arrays(
        x=o[:, 0], y=o[:, 1], z=o[:, 2], G_x=o[:, 3], G_y=o[:, 4], G_z=o[:, 5], names=sd.name
    )
    return gp.data.StructuralElement(
        name=sd.name, surface_points=points, orientations=orientations, color=color
    )


class _Field:
    """One GemPy model: scalar fields of its groups at arbitrary points, plus their isovalues."""

    def __init__(
        self, groups: list[tuple[str, list[SurfaceData]]], extent: tuple[float, ...]
    ) -> None:
        gp = _gempy()
        from gempy.core.color_generator import ColorsGenerator
        from gempy.core.data.options import InterpolationOptionsType
        from gempy_engine.core.data.stack_relation_type import StackRelationType

        palette = ["#2e7d32", "#c62828", "#1565c0", "#ef6c00", "#6a1b9a"]
        built = []
        k = 0
        for name, surfaces in groups:
            elements = []
            for sd in surfaces:
                elements.append(_element(gp, sd, palette[k % len(palette)]))
                k += 1
            built.append(
                gp.data.StructuralGroup(
                    name=name, elements=elements, structural_relation=StackRelationType.ERODE
                )
            )
        frame = gp.data.StructuralFrame(structural_groups=built, color_gen=ColorsGenerator())
        self._gp = gp
        self._model = gp.create_geomodel(
            project_name="bukit-hijau",
            extent=list(extent),
            resolution=[2, 2, 2],
            structural_frame=frame,
            intpolation_options_tye=InterpolationOptionsType.DENSE_GRID,
        )
        self.n_groups = len(groups)
        self.isovalues: list[Array] = []

    def evaluate(self, xyz: Array) -> list[Array]:
        """Scalar field of every group at the points (chunked)."""
        out: list[list[Array]] = [[] for _ in range(self.n_groups)]
        iso: list[Array] = [np.zeros(0)] * self.n_groups
        for i in range(0, len(xyz), _CHUNK):
            chunk = np.ascontiguousarray(xyz[i : i + _CHUNK], dtype=float)
            with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
                warnings.simplefilter("ignore")
                self._gp.compute_model_at(self._model, chunk)
            level = self._model.solutions.octrees_output[0]
            for g, output in enumerate(level.outputs):
                fields = output.scalar_fields.exported_fields
                out[g].append(np.asarray(fields.scalar_field, dtype=float)[-len(chunk) :])
                iso[g] = np.asarray(fields.scalar_field_at_surface_points, dtype=float)
        self.isovalues = iso
        return [np.concatenate(parts) if parts else np.zeros(0) for parts in out]


class GempyGeologicalModel:
    """Fitted model: lithology from GemPy fields, weathering and topography from surfaces."""

    def __init__(
        self,
        inputs: StructuralInputs,
        profile: WeatheringProfile,
        support_radius_m: float = 150.0,
        field_spacing_m: float = 30.0,
        stock_top_margin_m: float = 25.0,
    ) -> None:
        """Fit the GemPy models and the weathering profile from the structural inputs."""
        self._inputs = inputs
        # the stock is not extended above its shallowest logged contact (plus a margin for a blind
        # apex): an implicit field is not closed above the data and would otherwise fill the host
        self._stock_top = (
            float(inputs.stock.points[:, 2].max()) + stock_top_margin_m
            if inputs.stock is not None
            else float("inf")
        )
        self.profile = profile
        self._spacing = field_spacing_m
        self._support = cKDTree(inputs.support_points) if len(inputs.support_points) else None
        self._support_radius = support_radius_m
        self._body: _Field | None = None
        self._node_cache: dict[tuple[BlockModelDefinition, float], tuple[Any, Any, Any, Any]] = {}
        groups: list[tuple[str, list[SurfaceData]]] = []
        if inputs.stock is not None:
            groups.append(("stock", [inputs.stock]))
        if inputs.host is not None:
            groups.append(("host", [inputs.host]))
        if groups:
            self._body = _Field(groups, inputs.extent)
        self._fault = inputs.fault
        self._has_stock = inputs.stock is not None
        self._has_host = inputs.host is not None
        self._dyke: _Field | None = None
        if inputs.dyke_lower is not None and inputs.dyke_upper is not None:
            self._dyke = _Field([("dyke", [inputs.dyke_upper, inputs.dyke_lower])], inputs.extent)

    def _classify(
        self,
        xyz: Array,
        stock: list[Array] | None,
        body_restored: list[Array] | None,
        dyke_restored: list[Array] | None,
    ) -> NDArray[np.int8]:
        """Combine the fields by GemPy's erosion order: dyke over stock over host over basement.

        The stock field is read at the points themselves; the host and dyke fields are read at the
        points restored across the interpreted fault (the same points when there is no fault).
        """
        code = np.full(len(xyz), _AND, dtype=np.int8)
        if stock is not None and body_restored is not None and self._body is not None:
            k = 0
            stock_inside = np.zeros(len(xyz), dtype=bool)
            if self._has_stock:
                stock_inside = stock[0] >= self._body.isovalues[0][0]
                stock_inside &= self._near_data(xyz)
                stock_inside &= xyz[:, 2] <= self._stock_top
                k = 1
            if self._has_host:
                vcl = body_restored[k] >= self._body.isovalues[k][0]
                code[vcl] = _VCL
            code[stock_inside] = _POR
        if dyke_restored is not None and self._dyke is not None:
            iso = np.sort(self._dyke.isovalues[0])  # lower wall first
            code[(dyke_restored[0] >= iso[0]) & (dyke_restored[0] < iso[-1])] = _DYK
        return code

    def _restored(self, xyz: Array) -> Array:
        """Query points moved back across the interpreted fault (unchanged without one)."""
        return xyz if self._fault is None else self._fault.restore(xyz)

    def _near_data(self, xyz: Array) -> NDArray[np.bool_]:
        """Extrapolation guard: the stock is not allowed farther than the support radius from data."""
        if self._support is None:
            return np.ones(len(xyz), dtype=bool)
        dist, _ = self._support.query(xyz)
        return np.asarray(dist <= self._support_radius)

    def lithology_at(self, xyz: Array) -> NDArray[np.int8]:
        """Lithology codes at points by direct GemPy evaluation; ``AIR`` above topography."""
        stock = self._body.evaluate(xyz) if self._body is not None else None
        if self._fault is None:
            body, dyke = stock, self._dyke.evaluate(xyz) if self._dyke is not None else None
        else:
            moved = self._restored(xyz)
            body = self._body.evaluate(moved) if self._body is not None else None
            dyke = self._dyke.evaluate(moved) if self._dyke is not None else None
        return self._apply_air(xyz, self._classify(xyz, stock, body, dyke))

    def _apply_air(self, xyz: Array, code: NDArray[np.int8]) -> NDArray[np.int8]:
        air = xyz[:, 2] > self.profile.topography(xyz[:, :2])
        return np.where(air, np.int8(AIR), code).astype(np.int8)

    def weathering_at(self, xyz: Array) -> NDArray[np.int8]:
        """Weathering zone codes at points."""
        return self.profile.codes(xyz)

    def topography_at(self, xy: Array) -> Array:
        """Topographic elevation at plan positions."""
        return self.profile.topography(xy)

    def node_fields(
        self, definition: BlockModelDefinition
    ) -> tuple[list[Array], Array, list[Array] | None, list[Array] | None]:
        """Axes and GemPy fields on the coarse node grid of a block grid (cached).

        Returns ``(axes, nodes, body_fields, dyke_fields)``; the fields are flat arrays over
        ``nodes`` (meshgrid ``ij`` order).
        """
        key = (definition, self._spacing)
        if key not in self._node_cache:
            (x0, x1), (y0, y1), (z0, z1) = definition.extent()
            step = self._spacing
            axes = [
                np.linspace(lo, hi, max(int(np.ceil((hi - lo) / step)) + 1, 2))
                for lo, hi in ((x0, x1), (y0, y1), (z0, z1))
            ]
            g = np.meshgrid(*axes, indexing="ij")
            nodes = np.column_stack([a.ravel() for a in g])
            body = self._body.evaluate(nodes) if self._body is not None else None
            dyke = self._dyke.evaluate(nodes) if self._dyke is not None else None
            self._node_cache[key] = (axes, nodes, body, dyke)
        return self._node_cache[key]

    def lithology_on_grid(self, definition: BlockModelDefinition) -> NDArray[np.int8]:
        """Lithology at every block centroid from coarse GemPy nodes interpolated trilinearly."""
        axes, _, body_n, dyke_n = self.node_fields(definition)
        shape = tuple(len(a) for a in axes)
        centroids = definition.centroids()

        moved = self._restored(centroids)

        def interpolate(fields: list[Array] | None, at: Array) -> list[Array] | None:
            if fields is None:
                return None
            return [
                np.asarray(
                    RegularGridInterpolator(
                        tuple(axes),
                        v.reshape(shape),
                        method="linear",
                        bounds_error=False,
                        fill_value=None,
                    )(at)
                )
                for v in fields
            ]

        return self._apply_air(
            centroids,
            self._classify(
                centroids,
                interpolate(body_n, centroids),
                interpolate(body_n, moved),
                interpolate(dyke_n, moved),
            ),
        )

    @property
    def stock_isovalue(self) -> float | None:
        """Isovalue of the stock contact in its field (after the first evaluation)."""
        if self._body is None or not self._has_stock or not len(self._body.isovalues):
            return None
        return float(self._body.isovalues[0][0])

    def near_data(self, xyz: Array) -> NDArray[np.bool_]:
        """True where the point lies within the support radius of the drilling."""
        return self._near_data(xyz)

    @property
    def body_isovalues(self) -> list[Array]:
        """Isovalues of the stock and host elements (fields must have been evaluated)."""
        return self._body.isovalues if self._body is not None else []

    @property
    def dyke_isovalues(self) -> Array | None:
        """Sorted isovalues of the two dyke walls (fields must have been evaluated)."""
        return None if self._dyke is None else np.sort(self._dyke.isovalues[0])

    @property
    def has_stock(self) -> bool:
        """Whether a stock surface was modelled."""
        return self._has_stock

    @property
    def has_host(self) -> bool:
        """Whether a host contact was modelled."""
        return self._has_host

    @property
    def support_radius_m(self) -> float:
        """Distance beyond which the model is not trusted."""
        return self._support_radius


class GempyModeller:
    """``StructuralModeller`` adapter: builds a ``GempyGeologicalModel`` from structural inputs."""

    def __init__(
        self,
        support_radius_m: float = 150.0,
        field_spacing_m: float = 30.0,
        topography_smoothing: float = 0.5,
        depth_smoothing: float = 5.0,
        stock_top_margin_m: float = 25.0,
    ) -> None:
        """Parameters of the stock extrapolation guards, the grid field spacing and the smoothing."""
        self._support = support_radius_m
        self._stock_top_margin = stock_top_margin_m
        self._spacing = field_spacing_m
        self._topo_smooth = topography_smoothing
        self._depth_smooth = depth_smoothing

    def build(self, inputs: StructuralInputs) -> GempyGeologicalModel:
        """Fit the structural model."""
        profile = WeatheringProfile(
            inputs.collars,
            inputs.weathering_bases,
            self._topo_smooth,
            self._depth_smooth,
            dtm=inputs.topography,
        )
        return GempyGeologicalModel(
            inputs, profile, self._support, self._spacing, self._stock_top_margin
        )
