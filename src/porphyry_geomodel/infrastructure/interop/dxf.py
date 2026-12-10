"""DXF (AutoCAD R2018) exchange through ezdxf: 3D polylines for traces, 3DFACE meshes for surfaces.

Layers: ``DH_TRACES`` (one POLYLINE3D per hole, hole id stored as XDATA application ``PGM``),
``SURF_<name>`` (one 3DFACE per triangle; a triangle repeats its third corner as the fourth, as
every DXF consumer expects).
"""

from pathlib import Path

import ezdxf
import numpy as np
from ezdxf.audit import Auditor

from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.interop.common import (
    bundle_of,
    mesh_from_triangles,
    safe_name,
)
from porphyry_geomodel.infrastructure.interop.independent_checks import ogr_read_dxf

APPID = "PGM"
TRACE_LAYER = "DH_TRACES"
SURFACE_PREFIX = "SURF_"


def write_dxf(bundle: InteropBundle, path: Path) -> None:
    """Write traces and surfaces to one DXF file."""
    doc = ezdxf.new("R2018")
    doc.appids.add(APPID)
    doc.layers.add(TRACE_LAYER, color=3)
    msp = doc.modelspace()
    for trace in bundle.traces:
        pl = msp.add_polyline3d([tuple(p) for p in trace.xyz], dxfattribs={"layer": TRACE_LAYER})
        pl.set_xdata(APPID, [(1000, trace.hole_id)])
    for mesh in bundle.surfaces:
        layer = SURFACE_PREFIX + safe_name(mesh.name)
        if layer not in doc.layers:
            doc.layers.add(layer, color=5)
        for tri in mesh.vertices[mesh.faces]:
            a, b, c = (tuple(float(v) for v in p) for p in tri)
            msp.add_3dface([a, b, c, c], dxfattribs={"layer": layer})
    doc.saveas(path)


def audit_dxf(path: Path) -> list[str]:
    """Messages of the ezdxf audit of a DXF file (empty when clean)."""
    doc = ezdxf.readfile(path)
    auditor = Auditor(doc)
    auditor.run()
    return [str(e.message) for e in auditor.errors] + [str(f.message) for f in auditor.fixes]


def read_dxf(path: Path) -> InteropBundle:
    """Read traces (by XDATA hole id) and surfaces (by layer) from a DXF file."""
    doc = ezdxf.readfile(path)
    traces: list[HoleTrace] = []
    faces: dict[str, list[np.ndarray]] = {}
    for entity in doc.modelspace():
        if entity.dxftype() == "POLYLINE" and entity.dxf.layer == TRACE_LAYER:
            xyz = np.array([v.dxf.location.xyz for v in entity.vertices], dtype=float)
            hole_id = entity.get_xdata(APPID)[0].value
            seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
            traces.append(HoleTrace(hole_id, np.r_[0.0, np.cumsum(seg)], xyz))
        elif entity.dxftype() == "3DFACE" and entity.dxf.layer.startswith(SURFACE_PREFIX):
            corners = [entity.dxf.get(f"vtx{i}") for i in range(3)]
            faces.setdefault(entity.dxf.layer[len(SURFACE_PREFIX) :], []).append(
                np.array([c.xyz for c in corners], dtype=float)
            )
    surfaces = [mesh_from_triangles(name, np.array(tris)) for name, tris in faces.items()]
    return bundle_of(traces, surfaces)


class DxfExporter:
    """``InteropExporter`` for DXF; also a ``SurfaceImporter`` for its 3DFACE layers."""

    format_name = "dxf"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``<project>.dxf`` and fail if the ezdxf audit finds anything."""
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{safe_name(bundle.project)}.dxf"
        write_dxf(bundle, path)
        problems = audit_dxf(path)
        if problems:
            raise ValueError(f"DXF audit reported problems: {problems[:3]}")
        seen = ogr_read_dxf(path)  # an independent reader (GDAL/OGR) must find the same entities
        expected_faces = sum(m.n_faces for m in bundle.surfaces)
        if seen.n_lines != len(bundle.traces) or seen.n_polygons != expected_faces:
            raise ValueError(
                f"GDAL/OGR read {seen.n_lines} lines and {seen.n_polygons} polygons from the DXF, "
                f"expected {len(bundle.traces)} and {expected_faces}"
            )
        return [path]

    def read_back(self, directory: Path) -> InteropBundle:
        """Read the first DXF file of the directory."""
        return read_dxf(sorted(directory.glob("*.dxf"))[0])

    def read_surface(self, path: Path) -> SurfaceMesh:
        """``SurfaceImporter`` entry point: the first surface layer of a DXF file."""
        surfaces = read_dxf(path).surfaces
        if not surfaces:
            raise ValueError(f"{path} contains no 3DFACE surface")
        return surfaces[0]
