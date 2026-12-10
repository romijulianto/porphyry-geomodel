"""GeoPackage side of the field workflow: template with constraints, dataset reader and writer.

The template layers are in EPSG:4326 (GPS) and carry the standard's value lists as GeoPackage
schema-extension enum constraints (``gpkg_data_column_constraints``, read by GDAL as field
domains and shown by QGIS and QField as drop-down lists) plus SQLite triggers that make the
database itself reject an out-of-list code, an out-of-range number or a malformed date.
"""

import math
import sqlite3
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import shapely

from porphyry_geomodel.application.gis_model import DEFAULT_LICENSE, LayerData
from porphyry_geomodel.domain.field_data import (
    FIELD_LAYERS,
    ColumnSpec,
    FieldLayerSpec,
    FieldRecord,
    Kind,
)
from porphyry_geomodel.domain.standards import Standards
from porphyry_geomodel.infrastructure.geopackage import META_LAYER, GeoPackagePublisher

WGS84 = 4326
TEMPLATE_SOURCE = "porphyry-geomodel field mapping template (empty)"
SCHEMA_EXTENSION = "gpkg_schema"
_ISO_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


def _dtype(kind: Kind) -> str:
    return {Kind.TEXT: "object", Kind.DATE: "object", Kind.REAL: "float64", Kind.INT: "Int64"}[kind]


def _empty_frame(spec: FieldLayerSpec) -> gpd.GeoDataFrame:
    data = {c.name: pd.Series(dtype=_dtype(c.kind)) for c in spec.columns}
    return gpd.GeoDataFrame(data, geometry=gpd.GeoSeries([], crs=WGS84))


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _constraint_name(layer: str, column: str) -> str:
    return f"{layer}_{column}"


def _add_schema_metadata(
    con: sqlite3.Connection, spec: FieldLayerSpec, standards: Standards
) -> None:
    """Rows of ``gpkg_data_columns`` and ``gpkg_data_column_constraints`` (GeoPackage schema)."""
    for col in spec.columns:
        allowed = col.allowed(standards)
        constraint: str | None = None
        if allowed is not None:
            constraint = _constraint_name(spec.name, col.name)
            for code in allowed:
                con.execute(
                    "INSERT INTO gpkg_data_column_constraints "
                    "(constraint_name, constraint_type, value, description) "
                    "VALUES (?, 'enum', ?, ?)",
                    (constraint, code, col.title),
                )
        elif col.minimum is not None and col.maximum is not None:
            constraint = _constraint_name(spec.name, col.name)
            con.execute(
                "INSERT INTO gpkg_data_column_constraints (constraint_name, constraint_type, "
                "min, min_is_inclusive, max, max_is_inclusive, description) "
                "VALUES (?, 'range', ?, 1, ?, 1, ?)",
                (constraint, col.minimum, col.maximum, col.title),
            )
        con.execute(
            "INSERT INTO gpkg_data_columns (table_name, column_name, name, title, description, "
            "constraint_name) VALUES (?, ?, ?, ?, ?, ?)",
            (
                spec.name,
                col.name,
                col.name,
                col.title or col.name,
                "required" if col.required else "optional",
                constraint,
            ),
        )


def _checks(col: ColumnSpec, standards: Standards) -> list[tuple[str, str]]:
    """``(trigger_suffix, condition that is true when the new value is NOT acceptable)``."""
    name = f"NEW.{col.name}"
    allowed = col.allowed(standards)
    out: list[tuple[str, str]] = []
    if allowed is not None:
        listed = ", ".join(_quote(a) for a in allowed)
        out.append(("enum", f"{name} IS NOT NULL AND {name} NOT IN ({listed})"))
    if col.kind is Kind.DATE:
        out.append(("date", f"{name} IS NOT NULL AND {name} NOT GLOB {_quote(_ISO_GLOB)}"))
    if col.minimum is not None and col.maximum is not None and col.kind is not Kind.DATE:
        out.append(
            (
                "range",
                f"{name} IS NOT NULL AND ({name} < {col.minimum:g} OR {name} > {col.maximum:g})",
            )
        )
    return out


def _add_triggers(con: sqlite3.Connection, spec: FieldLayerSpec, standards: Standards) -> int:
    n = 0
    for col in spec.columns:
        for suffix, condition in _checks(col, standards):
            for event in ("insert", "update"):
                message = f"{spec.name}.{col.name}: {suffix} constraint violated"
                con.execute(
                    f"CREATE TRIGGER trg_{spec.name}_{col.name}_{suffix}_{event[:3]} "
                    f"BEFORE {event.upper()} ON {spec.name} WHEN {condition} "
                    f"BEGIN SELECT RAISE(ABORT, {_quote(message)}); END"
                )
                n += 1
    return n


def _register_schema_extension(con: sqlite3.Connection) -> None:
    uri = "http://www.geopackage.org/spec121/#extension_schema"
    for table in ("gpkg_data_columns", "gpkg_data_column_constraints"):
        con.execute(
            "INSERT OR IGNORE INTO gpkg_extensions (table_name, column_name, extension_name, "
            "definition, scope) VALUES (?, NULL, ?, ?, 'read-write')",
            (table, SCHEMA_EXTENSION, uri),
        )


_SCHEMA_DDL = (
    "CREATE TABLE IF NOT EXISTS gpkg_data_columns (table_name TEXT NOT NULL, "
    "column_name TEXT NOT NULL, name TEXT, title TEXT, description TEXT, mime_type TEXT, "
    "constraint_name TEXT, CONSTRAINT pk_gdc PRIMARY KEY (table_name, column_name), "
    "CONSTRAINT gdc_tn UNIQUE (table_name, name))",
    "CREATE TABLE IF NOT EXISTS gpkg_data_column_constraints (constraint_name TEXT NOT NULL, "
    "constraint_type TEXT NOT NULL, value TEXT, min NUMERIC, min_is_inclusive BOOLEAN, "
    "max NUMERIC, max_is_inclusive BOOLEAN, description TEXT, "
    "CONSTRAINT gdcc_ntv UNIQUE (constraint_name, constraint_type, value))",
)


class FieldTemplateWriter:
    """Builds ``field_mapping_template.gpkg``: empty layers, constraints, metadata."""

    def __init__(self, standards: Standards, created: date | None = None) -> None:
        """``created`` is the metadata date (today when omitted)."""
        self._standards, self._created = standards, created

    def write(self, path: Path) -> int:
        """Create the template (replacing an existing file); returns the number of triggers."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        for spec in FIELD_LAYERS:
            _empty_frame(spec).to_file(
                path, layer=spec.name, driver="GPKG", index=False, geometry_type="Point"
            )
        layers = [
            LayerData(
                name=spec.name,
                geometry_type="Point",
                epsg=WGS84,
                columns={c.name: [] for c in spec.columns},
                geometries=[],
                title=f"{spec.title} (template)",
                source=TEMPLATE_SOURCE,
                license=DEFAULT_LICENSE,
                synthetic=True,
            )
            for spec in FIELD_LAYERS
        ]
        GeoPackagePublisher(path, self._created).register_metadata(layers)
        n_triggers = 0
        with sqlite3.connect(path) as con:
            for ddl in _SCHEMA_DDL:
                con.execute(ddl)
            _register_schema_extension(con)
            for spec in FIELD_LAYERS:
                _add_schema_metadata(con, spec, self._standards)
                n_triggers += _add_triggers(con, spec, self._standards)
        return n_triggers


def _clean(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    return value.item() if hasattr(value, "item") else value


class GeoPackageFieldSource:
    """Reads the field layers of a GeoPackage (EPSG:4326 coordinates, any CRS is converted)."""

    def read(self, path: Path) -> list[FieldRecord]:
        """Every record of the known field layers present in the file."""
        present = {str(n) for n, _ in pyogrio.list_layers(path)}
        records: list[FieldRecord] = []
        for spec in FIELD_LAYERS:
            if spec.name not in present:
                continue
            frame = pyogrio.read_dataframe(path, layer=spec.name)
            if frame.crs is not None and frame.crs.to_epsg() != WGS84:
                frame = frame.to_crs(WGS84)
            names = [c.name for c in spec.columns]
            for row, (_, rec) in enumerate(frame.iterrows()):
                geom = rec.geometry
                has_point = geom is not None and not geom.is_empty
                records.append(
                    FieldRecord(
                        layer=spec.name,
                        row=row,
                        attributes={n: _clean(rec.get(n)) for n in names},
                        lon=float(geom.x) if has_point else None,
                        lat=float(geom.y) if has_point else None,
                    )
                )
        return records


def write_field_dataset(path: Path, records: Sequence[FieldRecord]) -> dict[str, int]:
    """Write records as a plain (unconstrained) field GeoPackage, as returned from the field.

    Used for the sample dataset; invalid values are kept on purpose so that the import use case
    can be shown rejecting them.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    counts: dict[str, int] = {}
    for spec in FIELD_LAYERS:
        mine = [r for r in records if r.layer == spec.name]
        counts[spec.name] = len(mine)
        data: dict[str, list[object]] = {
            c.name: [r.attributes.get(c.name) for r in mine] for c in spec.columns
        }
        points = [
            shapely.Point(r.lon, r.lat) if r.lon is not None and r.lat is not None else None
            for r in mine
        ]
        frame = gpd.GeoDataFrame(pd.DataFrame(data), geometry=points, crs=WGS84)
        for c in spec.columns:
            if c.kind in (Kind.REAL, Kind.INT):
                frame[c.name] = pd.to_numeric(frame[c.name], errors="coerce")
        frame.to_file(path, layer=spec.name, driver="GPKG", index=False)
    return counts


class GeoPackageFieldStore:
    """Reads field layers already loaded in the project GeoPackage."""

    def __init__(self, path: Path) -> None:
        """``path`` is the project GeoPackage (it may not exist yet)."""
        self._path = path

    def existing(self, layer: str) -> LayerData | None:
        """The layer with its metadata, or ``None`` when absent."""
        if not self._path.exists():
            return None
        names = {str(n) for n, _ in pyogrio.list_layers(self._path)}
        if layer not in names:
            return None
        frame = pyogrio.read_dataframe(self._path, layer=layer)
        meta = pyogrio.read_dataframe(self._path, layer=META_LAYER) if META_LAYER in names else None
        source, synthetic, title = "unknown", True, layer
        if meta is not None and (meta["layer_name"] == layer).any():
            row = meta[meta["layer_name"] == layer].iloc[0]
            source, synthetic, title = (
                str(row["source"]),
                bool(int(row["synthetic"])),
                str(row["title"]),
            )
        columns = {
            str(c): [_clean(v) for v in frame[c].tolist()] for c in frame.columns if c != "geometry"
        }
        epsg = frame.crs.to_epsg() if frame.crs is not None else None
        geometries = [
            str(g) for g in shapely.to_wkt(frame.geometry.values, rounding_precision=4, trim=False)
        ]
        return LayerData(
            name=layer,
            geometry_type="Point",
            epsg=epsg,
            columns=columns,
            geometries=geometries,
            title=title,
            source=source,
            synthetic=synthetic,
        )
