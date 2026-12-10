"""Surpac-style string (.str) and project triangle table (.tri) writers and readers.

String file (``.str``, free-format ASCII, comma separated)::

    <location>, <date>, <memo>,
    0, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000,          <- axis record
    <string no>, <Y>, <X>, <Z>, <D1>, ...                  <- one record per point
    0, 0.000, 0.000, 0.000,                                <- end of one string
    0, 0.000, 0.000, 0.000, END                            <- end of file

Surpac orders coordinates northing (Y), easting (X), elevation (Z). Strings of one kind share a
string number; the end-of-string record separates them.

Surfaces: a Surpac ``.dtm`` is not written. The text layout this module once wrote under that
extension could not be confirmed from an official GEOVIA/Dassault specification (the vendor help
describes the file formats, but only third-party pages were reachable when this was checked, and
those describe the DTM as a binary file that refers to a ``.str`` of vertices). A file that
carries the ``.dtm`` extension but is not what the package reads would mislead, so the repository's
own triangle table is named ``<name>.tri`` (``tri_no, p1, p2, p3``, 1-based, next to the
``<name>.str`` of its vertices). It is a project format that happens to reuse the ``.str``
layout for vertices; to bring a surface into Surpac, import the DXF or TSurf instead and let the
package build its own DTM.

The ``.str`` record layout follows what public third-party documentation describes (see below);
it has not been checked against the vendor manual or opened in Surpac, so the files are labelled
"string-style text" in the docs and are covered by a round-trip test of this module only.

References: Surpac string-file layout as described in the public Kirra documentation
(brentbuffham.github.io/kirra-docs, Surpac DTM/STR import: Y/X/Z order, 1-based indices,
descriptors D1..Dn) and the Datamine Studio "SUSTPE/SUPEST" process help
(docs.dataminesoftware.com), which documents the same record structure.
"""

from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.interop.common import bundle_of, fmt, safe_name

_HEADER_DATE = "01-Jan-2026"  # fixed so the same inputs give the same bytes
_AXIS = "0, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000,"
_END_STRING = "0, 0.000, 0.000, 0.000,"
_END_FILE = "0, 0.000, 0.000, 0.000, END"
TRACE_STRING_NO = 1
SECTION_STRING_NO = 2


def write_str(
    path: Path,
    strings: list[tuple[int, str, np.ndarray]],
    location: str,
    memo: str = "synthetic Bukit Hijau data",
) -> None:
    """Write strings ``(string_no, descriptor, xyz)``; the descriptor goes to D1 of each point."""
    lines = [f"{location}, {_HEADER_DATE}, {memo},", _AXIS]
    for number, descriptor, xyz in strings:
        for x, y, z in xyz:
            lines.append(f"{number}, {fmt(y)}, {fmt(x)}, {fmt(z)}, {descriptor},")
        lines.append(_END_STRING)
    lines.append(_END_FILE)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def read_str(path: Path) -> list[tuple[int, str, np.ndarray]]:
    """Read strings back as ``(string_no, descriptor, xyz)`` with xyz in X, Y, Z order."""
    strings: list[tuple[int, str, np.ndarray]] = []
    current: list[tuple[float, float, float]] = []
    number, descriptor = 0, ""
    for raw in path.read_text(encoding="utf-8").splitlines()[2:]:
        parts = [p.strip() for p in raw.split(",")]
        if not parts or parts[0] == "":
            continue
        no = int(parts[0])
        if no == 0:
            if current:
                strings.append((number, descriptor, np.array(current, dtype=float)))
                current = []
            if parts[-1] == "END":
                break
            continue
        number = no
        descriptor = parts[4] if len(parts) > 4 else ""
        current.append((float(parts[2]), float(parts[1]), float(parts[3])))
    return strings


def write_triangles(mesh: SurfaceMesh, directory: Path) -> list[Path]:
    """Write ``<name>.str`` (vertices) and ``<name>.tri`` (triangles) for one surface."""
    base = safe_name(mesh.name)
    str_path, tri_path = directory / f"{base}.str", directory / f"{base}.tri"
    write_str(str_path, [(1, mesh.name, mesh.vertices)], mesh.name)
    lines = [f"{mesh.name}, {_HEADER_DATE}, triangle table for {base}.str,", f"{mesh.n_faces}"]
    lines += [f"{i + 1}, {a + 1}, {b + 1}, {c + 1}" for i, (a, b, c) in enumerate(mesh.faces)]
    tri_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return [str_path, tri_path]


def read_triangles(tri_path: Path) -> SurfaceMesh:
    """Read a ``.tri`` together with the ``.str`` of the same name."""
    lines = tri_path.read_text(encoding="utf-8").splitlines()
    name = lines[0].split(",")[0].strip()
    faces = np.array(
        [[int(v) - 1 for v in ln.split(",")[1:4]] for ln in lines[2:] if ln.strip()], dtype=np.int64
    ).reshape(-1, 3)
    strings = read_str(tri_path.with_suffix(".str"))
    return SurfaceMesh(name, strings[0][2], faces)


class SurpacExporter:
    """``InteropExporter`` for Surpac: traces and section lines as strings, surfaces as string plus triangle table."""

    format_name = "surpac"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``drillhole_traces.str``, ``section_lines.str`` and one ``.str/.tri`` pair per surface."""
        directory.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        if bundle.traces:
            path = directory / "drillhole_traces.str"
            write_str(
                path,
                [(TRACE_STRING_NO, t.hole_id, t.xyz) for t in bundle.traces],
                f"{bundle.project} drillhole traces",
            )
            paths.append(path)
        if bundle.section_lines:
            path = directory / "section_lines.str"
            write_str(
                path,
                [(SECTION_STRING_NO, name, xyz) for name, xyz in bundle.section_lines],
                f"{bundle.project} section lines",
            )
            paths.append(path)
        for mesh in bundle.surfaces:
            paths += write_triangles(mesh, directory)
        return paths

    def read_back(self, directory: Path) -> InteropBundle:
        """Read traces and surfaces back (depths along hole are not stored in strings)."""
        traces = []
        trace_file = directory / "drillhole_traces.str"
        if trace_file.exists():
            for _, hole_id, xyz in read_str(trace_file):
                seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
                traces.append(HoleTrace(hole_id, np.r_[0.0, np.cumsum(seg)], xyz))
        surfaces = [read_triangles(p) for p in sorted(directory.glob("*.tri"))]
        return bundle_of(traces, surfaces)

    def read_surface(self, path: Path) -> SurfaceMesh:
        """``SurfaceImporter`` entry point (a ``.tri`` with its ``.str`` beside it)."""
        return read_triangles(path)
