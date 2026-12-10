"""GOCAD TSurf (.ts) writer and reader.

Layout (ASCII, one surface per file)::

    GOCAD TSurf 1
    HEADER { name: <name> }
    GOCAD_ORIGINAL_COORDINATE_SYSTEM ... END_ORIGINAL_COORDINATE_SYSTEM
    TFACE
    VRTX <id> <x> <y> <z>
    TRGL <id1> <id2> <id3>
    END

Reference: Paradigm/Emerson SKUA-GOCAD file format documentation (ASCII object files,
``TSurf``) and the open reader/writer implementations of GOCAD ASCII (e.g. in GemPy's and
Leapfrog's documented import of ``.ts``). ``ZPOSITIVE Elevation`` marks z as RL.
"""

from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.interop.common import bundle_of, fmt, safe_name


def write_tsurf(mesh: SurfaceMesh, path: Path) -> None:
    """Write one surface."""
    lines = [
        "GOCAD TSurf 1",
        "HEADER {",
        f"name: {mesh.name}",
        "}",
        "GOCAD_ORIGINAL_COORDINATE_SYSTEM",
        'NAME "local mine grid"',
        'AXIS_NAME "X" "Y" "Z"',
        'AXIS_UNIT "m" "m" "m"',
        "ZPOSITIVE Elevation",
        "END_ORIGINAL_COORDINATE_SYSTEM",
        "TFACE",
    ]
    lines += [
        f"VRTX {i + 1} {fmt(x)} {fmt(y)} {fmt(z)}" for i, (x, y, z) in enumerate(mesh.vertices)
    ]
    lines += [f"TRGL {a + 1} {b + 1} {c + 1}" for a, b, c in mesh.faces]
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def read_tsurf(path: Path) -> SurfaceMesh:
    """Read a surface written by ``write_tsurf`` (or any single-TFACE ASCII TSurf)."""
    name = path.stem
    ids: dict[int, int] = {}
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0].lower().startswith("name:"):
            name = raw.split(":", 1)[1].strip()
        elif parts[0] in ("VRTX", "PVRTX"):
            ids[int(parts[1])] = len(vertices)
            vertices.append((float(parts[2]), float(parts[3]), float(parts[4])))
        elif parts[0] == "TRGL":
            faces.append((ids[int(parts[1])], ids[int(parts[2])], ids[int(parts[3])]))
    return SurfaceMesh(
        name,
        np.array(vertices, dtype=float).reshape(-1, 3),
        np.array(faces, dtype=np.int64).reshape(-1, 3),
    )


class TSurfExporter:
    """``InteropExporter`` for GOCAD TSurf: one ``.ts`` file per surface."""

    format_name = "gocad-tsurf"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write every surface of the bundle."""
        directory.mkdir(parents=True, exist_ok=True)
        paths = []
        for mesh in bundle.surfaces:
            path = directory / f"{safe_name(mesh.name)}.ts"
            write_tsurf(mesh, path)
            paths.append(path)
        return paths

    def read_back(self, directory: Path) -> InteropBundle:
        """Read all ``.ts`` files of a directory."""
        return bundle_of(surfaces=[read_tsurf(p) for p in sorted(directory.glob("*.ts"))])

    def read_surface(self, path: Path) -> SurfaceMesh:
        """``SurfaceImporter`` entry point."""
        return read_tsurf(path)
