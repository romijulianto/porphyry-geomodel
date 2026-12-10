"""Surpac string (.str) and DTM (.dtm) writers and readers.

String file (``.str``, free-format ASCII, comma separated)::

    <location>, <date>, <memo>,
    0, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000,          <- axis record
    <string no>, <Y>, <X>, <Z>, <D1>, ...                  <- one record per point
    0, 0.000, 0.000, 0.000,                                <- end of one string
    0, 0.000, 0.000, 0.000, END                            <- end of file

Surpac orders coordinates northing (Y), easting (X), elevation (Z). Strings of one kind share a
string number; the end-of-string record separates them.

DTM: Surpac's native ``.dtm`` is proprietary and linked to its ``.str`` by a checksum. This
project writes the documented *pairing* instead: ``<name>.str`` holds the triangle vertices
(string 1, one string, 1-based point numbers by record order) and ``<name>.dtm`` is an ASCII
triangle table ``tri_no, p1, p2, p3``. It is a plain-text interchange of the same triangulation,
readable by the reader below and trivially convertible; it has *not* been validated against a
licensed Surpac installation.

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


def write_dtm(mesh: SurfaceMesh, directory: Path) -> list[Path]:
    """Write ``<name>.str`` (vertices) and ``<name>.dtm`` (triangles) for one surface."""
    base = safe_name(mesh.name)
    str_path, dtm_path = directory / f"{base}.str", directory / f"{base}.dtm"
    write_str(str_path, [(1, mesh.name, mesh.vertices)], mesh.name)
    lines = [f"{mesh.name}, {_HEADER_DATE}, triangle file for {base}.str,", f"{mesh.n_faces}"]
    lines += [f"{i + 1}, {a + 1}, {b + 1}, {c + 1}" for i, (a, b, c) in enumerate(mesh.faces)]
    dtm_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return [str_path, dtm_path]


def read_dtm(dtm_path: Path) -> SurfaceMesh:
    """Read a ``.dtm`` together with the ``.str`` of the same name."""
    lines = dtm_path.read_text(encoding="utf-8").splitlines()
    name = lines[0].split(",")[0].strip()
    faces = np.array(
        [[int(v) - 1 for v in ln.split(",")[1:4]] for ln in lines[2:] if ln.strip()], dtype=np.int64
    ).reshape(-1, 3)
    strings = read_str(dtm_path.with_suffix(".str"))
    return SurfaceMesh(name, strings[0][2], faces)


class SurpacExporter:
    """``InteropExporter`` for Surpac: traces and section lines as strings, surfaces as DTMs."""

    format_name = "surpac"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``drillhole_traces.str``, ``section_lines.str`` and one ``.str/.dtm`` pair per surface."""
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
            paths += write_dtm(mesh, directory)
        return paths

    def read_back(self, directory: Path) -> InteropBundle:
        """Read traces and surfaces back (depths along hole are not stored in strings)."""
        traces = []
        trace_file = directory / "drillhole_traces.str"
        if trace_file.exists():
            for _, hole_id, xyz in read_str(trace_file):
                seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
                traces.append(HoleTrace(hole_id, np.r_[0.0, np.cumsum(seg)], xyz))
        surfaces = [read_dtm(p) for p in sorted(directory.glob("*.dtm"))]
        return bundle_of(traces, surfaces)

    def read_surface(self, path: Path) -> SurfaceMesh:
        """``SurfaceImporter`` entry point (a ``.dtm`` with its ``.str`` beside it)."""
        return read_dtm(path)
