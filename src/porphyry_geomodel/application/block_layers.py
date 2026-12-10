"""Use case: block model, grade contour, section and imported-surface layers for the GeoPackage.

Everything starts in the mine grid and goes to the project UTM CRS through the one
``MineGridTransform`` (RL becomes elevation). The block layer is filtered (classified blocks at or
above a Cu cut-off, thinned by a stride) so the file stays small; the full block model is the CSV
and OMF export of the interoperability step.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_model import (
    ELEVATION_DATUM,
    LayerData,
    wkt_point,
    wkt_polygon,
    wkt_polygon_z,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS
from porphyry_geomodel.domain.interchange import SurfaceFootprint
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.structural import LITHOLOGY_CODES, WEATHERING_CODES

Array = NDArray[np.float64]
CLASS_NAMES = {1: "Inferred", 2: "Indicated", 3: "Measured"}


@dataclass(frozen=True)
class SectionLine:
    """A section line in plan, in mine-grid coordinates."""

    section_id: str
    start: tuple[float, float]
    end: tuple[float, float]


@dataclass(frozen=True)
class BlockLayerParams:
    """Selection of the published blocks and the contour levels."""

    min_cu_pct: float = 0.1
    stride: int = 2  # keep every n-th block along each axis (a 10 m model becomes a 20 m grid)
    contour_levels_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    slice_interval_m: float = 100.0  # elevation spacing of the horizontal contour slices


class GradedBlockSource(Protocol):
    """The block model, with its grade columns when the estimation step has run."""

    def load(self) -> BlockModel:
        """Read the block model."""
        ...


class ContourTracer(Protocol):
    """Traces iso-lines of a gridded value (``nan`` cells are holes)."""

    def trace(
        self, x: Array, y: Array, grid: Array, levels: Sequence[float]
    ) -> dict[float, list[Array]]:
        """Polylines ``(n, 2)`` per level for ``grid`` of shape ``(len(y), len(x))``."""
        ...


class ImportedSurfaceSource(Protocol):
    """Footprint and contours derived from a surface read back from an exchange file."""

    def load(self) -> SurfaceFootprint | None:
        """The products in mine-grid coordinates, or ``None`` when none were written yet."""
        ...


class StockSurfaceSource(Protocol):
    """The triangulated stock contact of the geological model (mine grid, RL)."""

    def load(self) -> SurfaceMesh | None:
        """The mesh, or ``None`` when the model step has not written it."""
        ...


def _wkt_line(xy: Array) -> str:
    return "LINESTRING (" + ", ".join(f"{x:.4f} {y:.4f}" for x, y in xy) + ")"


@dataclass
class BuildBlockLayers:
    """Build the block, contour, section and imported-footprint layers."""

    blocks: GradedBlockSource
    tracer: ContourTracer
    footprint: ImportedSurfaceSource | None
    transform: MineGridTransform
    utm_epsg: int
    params: BlockLayerParams = field(default_factory=BlockLayerParams)
    sections: Sequence[SectionLine] = ()
    stock_surface: StockSurfaceSource | None = None

    def execute(self) -> list[LayerData]:
        """The non-empty layers; none when there are no grades, sections or imported surface."""
        layers: list[LayerData] = []
        model = self.blocks.load()
        if "cu_ok" in model.extra and "class_code" in model.extra:
            layers.append(self._block_layer(model))
            layers.append(self._contour_layer(model))
        if self.sections:
            layers.append(self._section_layer())
        surface = self.footprint.load() if self.footprint is not None else None
        if surface is not None:
            layers.extend(self._surface_layers(surface))
        mesh = self.stock_surface.load() if self.stock_surface is not None else None
        if mesh is not None:
            layers.append(self._tin_layer(mesh))
        return [layer for layer in layers if layer.n_features > 0]

    def _tin_layer(self, mesh: SurfaceMesh) -> LayerData:
        """One 3D triangle per face (UTM, elevation): the stock surface PostGIS measures against."""
        v = mesh.vertices
        e, n = self.transform.to_utm(v[:, 0], v[:, 1])
        z = self.transform.rl_to_elevation(v[:, 2])
        geoms, areas = [], []
        for face in mesh.faces:
            corners = np.column_stack([e[face], n[face], z[face]])
            area = 0.5 * float(
                np.linalg.norm(np.cross(corners[1] - corners[0], corners[2] - corners[0]))
            )
            if area <= 0.0:  # a degenerate triangle carries no surface
                continue
            geoms.append(wkt_polygon_z([(float(x), float(y), float(h)) for x, y, h in corners]))
            areas.append(round(area, 2))
        return LayerData(
            name="geol_stock_tin_pl3d",
            geometry_type="Polygon Z",
            epsg=self.utm_epsg,
            vertical_datum=ELEVATION_DATUM,
            title=(
                f"Triangulated {mesh.name} surface of the geological model (one 3D triangle per "
                "row; the surface PostGIS measures 3D distances to)"
            ),
            columns={
                "surface": [mesh.name] * len(geoms),
                "triangle_no": list(range(1, len(geoms) + 1)),
                "area_m2": areas,
            },
            geometries=geoms,
        )

    def _selected(self, model: BlockModel) -> NDArray[np.bool_]:
        cu, cls = model.extra["cu_ok"], model.extra["class_code"]
        with np.errstate(invalid="ignore"):
            keep: NDArray[np.bool_] = model.in_ground & (cls >= 1) & (cu >= self.params.min_cu_pct)
        return keep

    def _block_layer(self, model: BlockModel) -> LayerData:
        d = model.definition
        idx = np.arange(d.n_blocks)
        ix, iy, iz = idx % d.nx, (idx // d.nx) % d.ny, idx // (d.nx * d.ny)
        s = max(1, self.params.stride)
        keep = self._selected(model) & (ix % s == 0) & (iy % s == 0) & (iz % s == 0)
        c = d.centroids()[keep]
        e, n = self.transform.to_utm(c[:, 0], c[:, 1])
        elev = self.transform.rl_to_elevation(c[:, 2])
        domain = model.extra.get("est_domain")
        names = [
            ALL_DOMAINS[int(v)] if domain is not None and np.isfinite(v) else ""
            for v in (domain[keep] if domain is not None else np.zeros(int(keep.sum())))
        ]
        au = model.extra.get("au_ok")
        return LayerData(
            name="bm_block_pt3d",
            geometry_type="Point Z",
            epsg=self.utm_epsg,
            vertical_datum=ELEVATION_DATUM,
            title=(
                f"Estimated block centroids, classified and Cu >= {self.params.min_cu_pct:g} % "
                f"(every {s} block, Z = elevation)"
            ),
            columns={
                "block_id": idx[keep].tolist(),
                "x_mine": np.round(c[:, 0], 2).tolist(),
                "y_mine": np.round(c[:, 1], 2).tolist(),
                "rl_m": np.round(c[:, 2], 2).tolist(),
                "lith": np.array(LITHOLOGY_CODES)[model.lithology[keep].astype(int)].tolist(),
                "weath": np.array(WEATHERING_CODES)[model.weathering[keep].astype(int)].tolist(),
                "domain": names,
                "cu_ok_pct": np.round(model.extra["cu_ok"][keep], 4).tolist(),
                "au_ok_ppm": (
                    np.round(au[keep], 4).tolist() if au is not None else [None] * len(names)
                ),
                "class_name": [
                    CLASS_NAMES.get(int(v), "Unclassified") for v in model.extra["class_code"][keep]
                ],
            },
            geometries=[
                wkt_point(float(a), float(b), float(z)) for a, b, z in zip(e, n, elev, strict=True)
            ],
        )

    def _slice_layers(self, model: BlockModel) -> list[int]:
        d = model.definition
        zc = d.z0 + (np.arange(d.nz) + 0.5) * d.dz
        elev = self.transform.rl_to_elevation(zc)
        step = self.params.slice_interval_m
        targets = np.arange(np.ceil(elev.min() / step) * step, elev.max() + 1e-9, step)
        return sorted({int(np.argmin(np.abs(elev - t))) for t in targets})

    def _contour_layer(self, model: BlockModel) -> LayerData:
        d = model.definition
        cu = np.where(self._selected(model), model.extra["cu_ok"], np.nan)
        grid3 = cu.reshape(d.nz, d.ny, d.nx)
        xs = (d.x0 + (np.arange(d.nx) + 0.5) * d.dx).astype(np.float64)
        ys = (d.y0 + (np.arange(d.ny) + 0.5) * d.dy).astype(np.float64)
        levels = self.params.contour_levels_pct
        geoms: list[str] = []
        cols: dict[str, list[object]] = {"level_pct": [], "elevation_m": [], "rl_m": []}
        for k in self._slice_layers(model):
            rl = d.z0 + (k + 0.5) * d.dz
            elevation = float(self.transform.rl_to_elevation(rl))
            if not np.isfinite(grid3[k]).any():
                continue
            for level, lines in self.tracer.trace(xs, ys, grid3[k], levels).items():
                for xy in lines:
                    if len(xy) < 2:
                        continue
                    e, n = self.transform.to_utm(xy[:, 0], xy[:, 1])
                    geoms.append(_wkt_line(np.column_stack([e, n])))
                    cols["level_pct"].append(float(level))
                    cols["elevation_m"].append(round(elevation, 2))
                    cols["rl_m"].append(round(float(rl), 2))
        return LayerData(
            name="bm_cu_contour_ln",
            geometry_type="LineString",
            epsg=self.utm_epsg,
            title="Cu grade contours (kriged blocks) on horizontal slices; one slice per "
            f"{self.params.slice_interval_m:g} m of elevation",
            columns=cols,
            geometries=geoms,
        )

    def _section_layer(self) -> LayerData:
        geoms, lengths = [], []
        for s in self.sections:
            e, n = self.transform.to_utm(
                np.array([s.start[0], s.end[0]]), np.array([s.start[1], s.end[1]])
            )
            geoms.append(_wkt_line(np.column_stack([e, n])))
            lengths.append(round(float(np.hypot(s.end[0] - s.start[0], s.end[1] - s.start[1])), 2))
        return LayerData(
            name="geol_section_ln",
            geometry_type="LineString",
            epsg=self.utm_epsg,
            title="Section lines in plan (cross-sections of the geological model)",
            columns={"section_id": [s.section_id for s in self.sections], "length_m": lengths},
            geometries=geoms,
        )

    def _surface_layers(self, surface: SurfaceFootprint) -> list[LayerData]:
        rings = []
        for ring in surface.footprint:
            e, n = self.transform.to_utm(ring[:, 0], ring[:, 1])
            rings.append(wkt_polygon(list(zip(e.tolist(), n.tolist(), strict=True))))
        footprint = LayerData(
            name="geol_stock_footprint_pl",
            geometry_type="Polygon",
            epsg=self.utm_epsg,
            title=f"Plan footprint of the {surface.name} surface imported back from GOCAD TSurf",
            columns={
                "surface": [surface.name] * len(rings),
                "area_m2": [round(surface.area_m2, 1)] * len(rings),
            },
            geometries=rings,
        )
        geoms: list[str] = []
        cols: dict[str, list[object]] = {"surface": [], "elevation_m": [], "rl_m": []}
        for level_rl, parts in surface.contours:
            for xy in parts:
                e, n = self.transform.to_utm(xy[:, 0], xy[:, 1])
                geoms.append(_wkt_line(np.column_stack([e, n])))
                cols["surface"].append(surface.name)
                cols["elevation_m"].append(
                    round(float(self.transform.rl_to_elevation(level_rl)), 2)
                )
                cols["rl_m"].append(round(level_rl, 2))
        contours = LayerData(
            name="geol_stock_contour_ln",
            geometry_type="LineString",
            epsg=self.utm_epsg,
            title=f"Elevation contours of the {surface.name} surface imported from GOCAD TSurf",
            columns=cols,
            geometries=geoms,
        )
        return [footprint, contours]
