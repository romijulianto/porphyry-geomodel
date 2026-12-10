"""Open Mining Format (OMF v1, the ``omf`` package): drillhole traces, surfaces, block model.

One ``.omf`` project holds a line set of all traces (hole id as segment data), one surface
element per mesh and a volume element for the block model with cell data. OMF stores float64
geometry, so the round trip is exact.
"""

from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.interop.common import bundle_of, safe_name
from porphyry_geomodel.infrastructure.interop.independent_checks import omf_validate_file

TRACES = "drillhole_traces"
BLOCKS = "block_model"


def _omf() -> object:
    import omf

    return omf


class OmfExporter:
    """``InteropExporter`` for OMF v1."""

    format_name = "omf"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``<project>.omf``."""
        omf = _omf()
        directory.mkdir(parents=True, exist_ok=True)
        project = omf.Project(
            name=bundle.project, description="Synthetic Bukit Hijau data (mine grid)"
        )  # type: ignore[attr-defined]
        elements = []
        if bundle.traces:
            vertices = np.vstack([t.xyz for t in bundle.traces])
            segments, hole_of_segment, start = [], [], 0
            for t in bundle.traces:
                n = len(t.xyz)
                segments += [(start + i, start + i + 1) for i in range(n - 1)]
                hole_of_segment += [t.hole_id] * (n - 1)
                start += n
            line = omf.LineSetElement(  # type: ignore[attr-defined]
                name=TRACES,
                geometry=omf.LineSetGeometry(  # type: ignore[attr-defined]
                    vertices=vertices, segments=np.array(segments, dtype=np.uint32)
                ),
            )
            line.data = [omf.StringData(name="hole_id", array=hole_of_segment, location="segments")]  # type: ignore[attr-defined]
            elements.append(line)
        for mesh in bundle.surfaces:
            elements.append(
                omf.SurfaceElement(  # type: ignore[attr-defined]
                    name=mesh.name,
                    geometry=omf.SurfaceGeometry(  # type: ignore[attr-defined]
                        vertices=mesh.vertices, triangles=mesh.faces.astype(np.uint32)
                    ),
                )
            )
        if bundle.blocks is not None:
            d = bundle.blocks.definition
            volume = omf.VolumeElement(  # type: ignore[attr-defined]
                name=BLOCKS,
                geometry=omf.VolumeGridGeometry(  # type: ignore[attr-defined]
                    tensor_u=np.full(d.nx, d.dx),
                    tensor_v=np.full(d.ny, d.dy),
                    tensor_w=np.full(d.nz, d.dz),
                    origin=np.array([d.x0, d.y0, d.z0]),
                    axis_u=[1, 0, 0],
                    axis_v=[0, 1, 0],
                    axis_w=[0, 0, 1],
                ),
            )
            volume.data = [
                omf.ScalarData(
                    name="lith_code", array=bundle.blocks.lithology.astype(float), location="cells"
                ),  # type: ignore[attr-defined]
                omf.ScalarData(
                    name="weath_code",
                    array=bundle.blocks.weathering.astype(float),
                    location="cells",
                ),  # type: ignore[attr-defined]
                omf.ScalarData(
                    name="domain_code",
                    array=bundle.blocks.domain_code.astype(float),
                    location="cells",
                ),  # type: ignore[attr-defined]
            ]
            elements.append(volume)
        project.elements = elements
        project.validate()
        path = directory / f"{safe_name(bundle.project)}.omf"
        omf.OMFWriter(project, str(path))  # type: ignore[attr-defined]
        problems = omf_validate_file(path)  # the saved file, re-read by the omf package
        if problems:
            raise ValueError(f"OMF validation reported problems: {problems[:3]}")
        return [path]

    def read_back(self, directory: Path) -> InteropBundle:
        """Read the first ``.omf`` project of the directory."""
        omf = _omf()
        path = sorted(directory.glob("*.omf"))[0]
        project = omf.OMFReader(str(path)).get_project()  # type: ignore[attr-defined]
        traces: list[HoleTrace] = []
        surfaces: list[SurfaceMesh] = []
        blocks: BlockModel | None = None
        for el in project.elements:
            geo = el.geometry
            if el.name == TRACES:
                vertices = np.array(geo.vertices, dtype=float)
                segments = np.array(geo.segments, dtype=np.int64)
                holes = list(el.data[0].array)
                order: dict[str, list[int]] = {}
                for (a, b), hole in zip(segments, holes, strict=True):
                    idx = order.setdefault(hole, [int(a)])
                    idx.append(int(b))
                for hole, idx in order.items():
                    xyz = vertices[idx]
                    seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
                    traces.append(HoleTrace(hole, np.r_[0.0, np.cumsum(seg)], xyz))
            elif el.name == BLOCKS:
                d = BlockModelDefinition(
                    float(geo.origin[0]), float(geo.origin[1]), float(geo.origin[2]),
                    float(geo.tensor_u[0]), float(geo.tensor_v[0]), float(geo.tensor_w[0]),
                    len(geo.tensor_u), len(geo.tensor_v), len(geo.tensor_w),
                )  # fmt: skip
                cols = {c.name: np.array(c.array, dtype=float) for c in el.data}
                blocks = BlockModel(
                    d, cols["lith_code"].astype(np.int8), cols["weath_code"].astype(np.int8)
                )
            else:
                surfaces.append(
                    SurfaceMesh(
                        el.name,
                        np.array(geo.vertices, dtype=float),
                        np.array(geo.triangles, dtype=np.int64),
                    )
                )
        return bundle_of(traces, surfaces, blocks)
