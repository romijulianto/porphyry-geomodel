"""Constraint layers in four exchange formats, and their source in the project GeoPackage (AC88).

Formats (each layer is a set of closed 3D polylines in the mine grid, X, Y, RL):

* **DXF** (``dxf/``, ezdxf): one named layer ``CON_<NAME>`` per layer, one closed POLYLINE3D per
  feature, feature id and label in XDATA application ``PGM``. Read back by ezdxf and by GDAL/OGR.
* **GOCAD PLine** (``gocad-pline/``): one ``<NAME>.pl`` per layer, one ``GOCAD PLine 1`` object
  per feature (``ILINE``, ``VRTX``, ``SEG``, the last segment closes the ring). The layout follows
  the public descriptions of GOCAD ASCII objects used for the TSurf writer; it was not checked
  against the vendor specification or opened in GOCAD/SKUA, so it is **unverified**.
* **Surpac-style strings** (``surpac/``): one ``<NAME>.str`` per layer, one string per feature
  with the first point repeated at the end to close it, feature id as descriptor D1. The record
  layout is the one of ``surpac.py`` and is **unverified** for the same reasons (ADR-0015).
* **OMF** (``omf/``): one line-set element per layer, vertices of all rings, one closing segment
  per ring, feature id as segment data. Re-read and validated by the ``omf`` package.
"""

from collections.abc import Sequence
from pathlib import Path

import ezdxf
import geopandas as gpd
import numpy as np
import pyogrio
from ezdxf.audit import Auditor
from numpy.typing import NDArray

from porphyry_geomodel.domain.constraint_layers import (
    ConstraintFeature,
    ConstraintLayer,
    SourceFeature,
    SourceLayer,
)
from porphyry_geomodel.infrastructure.interop.common import fmt, safe_name
from porphyry_geomodel.infrastructure.interop.independent_checks import (
    ogr_read_dxf_polylines,
    omf_validate_file,
)
from porphyry_geomodel.infrastructure.interop.surpac import read_str, write_str

APPID = "PGM"
DXF_PREFIX = "CON_"

#: (layer name, title, GeoPackage layer, id column, label column)
SOURCES = (
    ("PERMIT", "Permit boundary (WIUP-style, synthetic)", "permit_boundary_pl", "permit_id", "permit_id"),
    ("FOREST", "Forest-area status overlay (synthetic)", "land_forest_pl", "zone_id", "code"),
    ("SPATIAL_PLAN", "Spatial-plan zoning overlay (synthetic)", "land_spatialplan_pl", "zone_id", "code"),
    ("NEIGHBOUR_IUP", "Neighbouring exploration permit (synthetic)", "land_neighbourpermit_pl", "zone_id", "code"),
    ("TARGETS", "Ranked drill targets (synthetic)", "target_drill_pl", "target_id", "target_id"),
)  # fmt: skip
RIVER_BUFFER = ("RIVER_BUFFER", "River-margin buffer (spatial-plan zone, synthetic)")


class GeoPackageConstraintSource:
    """Reads the constraint layers from the project GeoPackage (EPSG:9490, SRGI2013 / UTM 50S).

    Spatial-plan zones whose ``code`` is in ``river_codes`` are the river buffer; the others stay
    in the spatial-plan layer. A layer that is absent or empty is left out.
    """

    def __init__(self, gpkg: Path, river_codes: Sequence[str] = ("PROT",)) -> None:
        """``gpkg``: the project GeoPackage."""
        self._gpkg, self._river = gpkg, tuple(river_codes)

    def load(self) -> list[SourceLayer]:
        """Source layers in the order of ``SOURCES`` with the river buffer after the plan."""
        present = {str(n) for n, _ in pyogrio.list_layers(self._gpkg)}
        layers: list[SourceLayer] = []
        for name, title, table, id_col, label_col in SOURCES:
            if table not in present:
                continue
            frame = gpd.read_file(self._gpkg, layer=table)
            if frame.crs is not None and frame.crs.to_epsg() != 9490:
                raise ValueError(f"{table} is in {frame.crs}, expected EPSG:9490")
            if name == "SPATIAL_PLAN":
                is_river = frame[label_col].isin(self._river)
                river = self._features(frame[is_river], id_col, label_col)
                layers.append(
                    SourceLayer(
                        name, title, table, self._features(frame[~is_river], id_col, label_col)
                    )
                )
                layers.append(SourceLayer(RIVER_BUFFER[0], RIVER_BUFFER[1], table, river))
            else:
                layers.append(
                    SourceLayer(name, title, table, self._features(frame, id_col, label_col))
                )
        return layers

    @staticmethod
    def _features(
        frame: gpd.GeoDataFrame, id_col: str, label_col: str
    ) -> tuple[SourceFeature, ...]:
        out = []
        for _, row in frame.iterrows():
            parts = (
                list(row.geometry.geoms)
                if row.geometry.geom_type == "MultiPolygon"
                else [row.geometry]
            )
            for k, poly in enumerate(parts):
                if len(poly.interiors):
                    raise ValueError(f"{row[id_col]}: polygons with holes are not exported")
                ring = np.asarray(poly.exterior.coords, dtype=float)[
                    :-1, :2
                ]  # drop the closing point
                suffix = f"-{k + 1}" if len(parts) > 1 else ""
                out.append(SourceFeature(f"{row[id_col]}{suffix}", str(row[label_col]), ring))
        return tuple(out)


# -- DXF -----------------------------------------------------------------------------------


class DxfConstraintExporter:
    """Named DXF layers of closed 3D polylines; audited by ezdxf and read by GDAL/OGR."""

    format_name = "dxf"

    def export(self, layers: Sequence[ConstraintLayer], directory: Path) -> list[Path]:
        """Write ``bukit-hijau_constraints.dxf`` and fail on any audit finding."""
        directory.mkdir(parents=True, exist_ok=True)
        doc = ezdxf.new("R2018")
        doc.appids.add(APPID)
        msp = doc.modelspace()
        for i, layer in enumerate(layers):
            doc.layers.add(DXF_PREFIX + layer.name, color=1 + i % 7)
            for f in layer.features:
                pl = msp.add_polyline3d(
                    [tuple(float(v) for v in p) for p in f.xyz],
                    close=True,
                    dxfattribs={"layer": DXF_PREFIX + layer.name},
                )
                pl.set_xdata(APPID, [(1000, f.feature_id), (1000, f.label)])
        path = directory / "bukit-hijau_constraints.dxf"
        doc.saveas(path)
        audit = Auditor(ezdxf.readfile(path))
        audit.run()
        problems = [str(e.message) for e in audit.errors] + [str(x.message) for x in audit.fixes]
        if problems:
            raise ValueError(f"DXF audit reported problems: {problems[:3]}")
        seen = ogr_read_dxf_polylines(path)  # an independent reader must see every feature
        for layer in layers:
            got = seen.get(DXF_PREFIX + layer.name, [])
            if len(got) != len(layer.features):
                raise ValueError(
                    f"GDAL/OGR read {len(got)} features on {DXF_PREFIX + layer.name}, "
                    f"expected {len(layer.features)}"
                )
        return [path]

    def read_back(self, directory: Path) -> list[ConstraintLayer]:
        """Read the layers with ezdxf (feature ids come from XDATA)."""
        doc = ezdxf.readfile(sorted(directory.glob("*.dxf"))[0])
        grouped: dict[str, list[ConstraintFeature]] = {}
        for e in doc.modelspace():
            if e.dxftype() != "POLYLINE" or not e.dxf.layer.startswith(DXF_PREFIX):
                continue
            xyz = np.array([v.dxf.location.xyz for v in e.vertices], dtype=float)
            data = e.get_xdata(APPID)
            grouped.setdefault(e.dxf.layer[len(DXF_PREFIX) :], []).append(
                ConstraintFeature(data[0].value, data[1].value, xyz)
            )
        return [ConstraintLayer(n, n, "", tuple(f)) for n, f in grouped.items()]


def ogr_features(directory: Path) -> dict[str, list[NDArray[np.float64]]]:
    """The DXF of ``directory`` as read by GDAL/OGR: layer name to a list of (n, 3) arrays."""
    return ogr_read_dxf_polylines(sorted(directory.glob("*.dxf"))[0])


# -- GOCAD PLine ---------------------------------------------------------------------------


class PLineConstraintExporter:
    """GOCAD PLine objects, one file per layer (layout unverified, see the module text)."""

    format_name = "gocad-pline"

    def export(self, layers: Sequence[ConstraintLayer], directory: Path) -> list[Path]:
        """Write ``<NAME>.pl`` per layer."""
        directory.mkdir(parents=True, exist_ok=True)
        paths = []
        for layer in layers:
            lines: list[str] = []
            for f in layer.features:
                n = len(f.xyz)
                lines += [
                    "GOCAD PLine 1",
                    "HEADER {",
                    f"name: {layer.name}__{safe_name(f.feature_id)}",
                    "}",
                    "GOCAD_ORIGINAL_COORDINATE_SYSTEM",
                    'NAME "local mine grid"',
                    'AXIS_NAME "X" "Y" "Z"',
                    'AXIS_UNIT "m" "m" "m"',
                    "ZPOSITIVE Elevation",
                    "END_ORIGINAL_COORDINATE_SYSTEM",
                    "ILINE",
                ]
                lines += [
                    f"VRTX {i + 1} {fmt(x)} {fmt(y)} {fmt(z)}" for i, (x, y, z) in enumerate(f.xyz)
                ]
                lines += [
                    f"SEG {i + 1} {(i + 1) % n + 1}" for i in range(n)
                ]  # the last closes the ring
                lines.append("END")
            path = directory / f"{safe_name(layer.name)}.pl"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            paths.append(path)
        return paths

    def read_back(self, directory: Path) -> list[ConstraintLayer]:
        """Read every ``.pl`` file; the feature id is the part of the name after ``__``."""
        layers = []
        for path in sorted(directory.glob("*.pl")):
            features: list[ConstraintFeature] = []
            name, ident, pts = path.stem, "", []
            for raw in path.read_text(encoding="utf-8").splitlines():
                parts = raw.split()
                if not parts:
                    continue
                if parts[0] == "name:":
                    ident = parts[1].split("__", 1)[1]
                elif parts[0] == "VRTX":
                    pts.append((float(parts[2]), float(parts[3]), float(parts[4])))
                elif parts[0] == "END":
                    features.append(ConstraintFeature(ident, "", np.array(pts, dtype=float)))
                    pts = []
            layers.append(ConstraintLayer(name, name, "", tuple(features)))
        return layers


# -- Surpac-style strings ------------------------------------------------------------------


class SurpacConstraintExporter:
    """Surpac-style ``.str`` per layer: one closed string per feature (layout unverified)."""

    format_name = "surpac"

    def export(self, layers: Sequence[ConstraintLayer], directory: Path) -> list[Path]:
        """Write ``<NAME>.str``; the string number is the position of the layer (1-based)."""
        directory.mkdir(parents=True, exist_ok=True)
        paths = []
        for number, layer in enumerate(layers, start=1):
            strings = [
                (number, f.feature_id, np.vstack([f.xyz, f.xyz[:1]])) for f in layer.features
            ]
            path = directory / f"{safe_name(layer.name)}.str"
            write_str(path, strings, f"{layer.name} constraint strings")
            paths.append(path)
        return paths

    def read_back(self, directory: Path) -> list[ConstraintLayer]:
        """Read every ``.str``; the repeated closing point is dropped."""
        layers = []
        for path in sorted(directory.glob("*.str")):
            features = [ConstraintFeature(desc, "", xyz[:-1]) for _, desc, xyz in read_str(path)]
            layers.append(ConstraintLayer(path.stem, path.stem, "", tuple(features)))
        return layers


# -- OMF -----------------------------------------------------------------------------------


class OmfConstraintExporter:
    """One OMF line-set element per layer; re-read and validated by the ``omf`` package."""

    format_name = "omf"

    def export(self, layers: Sequence[ConstraintLayer], directory: Path) -> list[Path]:
        """Write ``bukit-hijau_constraints.omf``."""
        import omf

        directory.mkdir(parents=True, exist_ok=True)
        project = omf.Project(
            name="bukit-hijau constraints",
            description="Synthetic constraint layers in the local mine grid (X, Y, RL)",
        )  # type: ignore[attr-defined]
        elements = []
        for layer in layers:
            vertices = np.vstack([f.xyz for f in layer.features])
            segments, ids, start = [], [], 0
            for f in layer.features:
                n = len(f.xyz)
                segments += [(start + i, start + (i + 1) % n) for i in range(n)]
                ids += [f.feature_id] * n
                start += n
            element = omf.LineSetElement(  # type: ignore[attr-defined]
                name=layer.name,
                description=layer.title,
                geometry=omf.LineSetGeometry(  # type: ignore[attr-defined]
                    vertices=vertices, segments=np.array(segments, dtype=np.uint32)
                ),
            )
            element.data = [omf.StringData(name="feature_id", array=ids, location="segments")]  # type: ignore[attr-defined]
            elements.append(element)
        project.elements = elements
        project.validate()
        path = directory / "bukit-hijau_constraints.omf"
        omf.OMFWriter(project, str(path))  # type: ignore[attr-defined]
        problems = omf_validate_file(path)
        if problems:
            raise ValueError(f"OMF validation reported problems: {problems[:3]}")
        return [path]

    def read_back(self, directory: Path) -> list[ConstraintLayer]:
        """Read the project with the ``omf`` package and rebuild the rings."""
        import omf

        project = omf.OMFReader(str(sorted(directory.glob("*.omf"))[0])).get_project()  # type: ignore[attr-defined]
        layers = []
        for el in project.elements:
            vertices = np.array(el.geometry.vertices, dtype=float)
            segments = np.array(el.geometry.segments, dtype=np.int64)
            ids = list(el.data[0].array)
            order: dict[str, list[int]] = {}
            for (a, _), ident in zip(segments, ids, strict=True):
                order.setdefault(ident, []).append(int(a))
            features = tuple(ConstraintFeature(i, "", vertices[idx]) for i, idx in order.items())
            layers.append(ConstraintLayer(el.name, el.name, "", features))
        return layers


CONSTRAINT_EXPORTERS = (
    DxfConstraintExporter,
    PLineConstraintExporter,
    SurpacConstraintExporter,
    OmfConstraintExporter,
)
READERS = {
    "dxf": "ezdxf (audit and read) and GDAL/OGR through pyogrio (feature count per layer; "
    "vertices compared in the tests)",
    "omf": "the omf package (re-read and validate)",
    "gocad-pline": "this repository's own reader (no open GOCAD reader is installed)",
    "surpac": "this repository's own reader (no open Surpac reader is installed)",
}
