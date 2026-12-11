"""The published layers satisfy every rule that ``sql/postgis/schema.sql`` enforces (AC16, AC60).

PostGIS rejects a row that breaks a primary key, a foreign key, a ``CHECK``, an ``EXCLUDE`` or a
geometry type or SRID; the GeoPackage (SQLite) accepts all of them. These tests run the same rules
on the ``LayerData`` that both stores consume, without a database, so a record that PostGIS would
refuse fails here and not first in CI. Everything is read from the DDL itself: primary keys,
``NOT NULL`` columns, numeric precisions, foreign keys, geometry types, SRIDs and the ``CHECK``
expressions, which are translated to Python predicates (``translate_check``). Only the ``EXCLUDE``
rule (no overlapping intervals of one hole) is implemented by hand and tied to the DDL by
``test_the_five_exclusion_constraints``.
"""

import itertools
import math
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import pyproj
import shapely

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.application.publish_gis import BuildProjectLayers
from porphyry_geomodel.domain.standards import duplicate_keys
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.postgis_layers import (
    CODE_TABLES,
    EXTENSION_FILES,
    LOAD_ORDER,
    SKIPPED_LAYERS,
    SQL_DIR,
)
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.georeference import raw_repository
from tests.integration.gis.conftest import GisWorkspace

SCHEMA = SQL_DIR / "schema.sql"
Row = dict[str, object]


@dataclass
class Column:
    """One column of the DDL."""

    not_null: bool = False
    numeric: tuple[int, int] | None = None
    references: tuple[str, str] | None = None


@dataclass
class Table:
    """One table of the DDL."""

    columns: dict[str, Column] = field(default_factory=dict)
    primary_key: tuple[str, ...] = ()
    srid: int | None = None
    geometry_type: str | None = None
    no_overlap: bool = False
    checks: list[str] = field(default_factory=list)
    composite_references: list[tuple[tuple[str, ...], str, tuple[str, ...]]] = field(
        default_factory=list
    )


_COLUMN = re.compile(
    r"(?P<name>\w+)\s+(?P<type>text|integer|date|numeric\(\d+,\s*\d+\)|geometry\(\w+,\s*\d+\))"
    r"(?P<attrs>[^,]*)"
)
_CHECK = re.compile(r"CHECK \((.*)\)\s*,?\s*$")


def translate_check(expression: str) -> str:
    """The SQL ``CHECK`` expression as a Python expression over the column names."""
    e = expression.replace("ST_Z(geom)", "__z")
    e = re.sub(r"(\w+) BETWEEN (-?\d+(?:\.\d+)?) AND (-?\d+(?:\.\d+)?)", r"(\2 <= \1 <= \3)", e)
    e = re.sub(r"length\((\w+)\)", r"len(\1)", e)
    e = re.sub(r"(\w+) IS NULL", r"(\1 is None)", e)
    e = re.sub(r"\bAND\b", "and", e)
    e = re.sub(r"\bOR\b", "or", e)
    e = re.sub(r"\bIN\b", "in", e)
    return re.sub(r"(?<![<>!=])=(?!=)", "==", e)


def check_predicate(expression: str) -> Callable[[Row], bool | None]:
    """Predicate of a ``CHECK``: ``None`` when SQL would evaluate it to NULL (which passes)."""
    code = compile(translate_check(expression), "<check>", "eval")
    names = [n for n in code.co_names if n not in {"abs", "len", "is_none"}]
    null_safe = "IS NULL" in expression

    def predicate(row: Row) -> bool | None:
        scope = {n: row.get(n) for n in names}
        if not null_safe and any(v is None for v in scope.values()):
            return None
        return bool(eval(code, {"abs": abs, "len": len}, scope))

    return predicate


def _missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def parse_schema(text: str) -> dict[str, Table]:
    """Tables, keys, ``NOT NULL`` columns, precisions, foreign keys, geometry and checks."""
    tables: dict[str, Table] = {}
    text = text.replace("\r\n", "\n")  # a Windows checkout may convert the line endings
    for match in re.finditer(
        r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\);[ \t]*$", text, re.DOTALL | re.MULTILINE
    ):
        table = Table()
        body = re.sub(r"--[^\n]*", "", match.group(2))
        table.no_overlap = "EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m" in body
        for fk in re.finditer(r"FOREIGN KEY \(([^)]*)\)\s+REFERENCES (\w+) \(([^)]*)\)", body):
            table.composite_references.append(
                (
                    tuple(c.strip() for c in fk.group(1).split(",")),
                    fk.group(2),
                    tuple(c.strip() for c in fk.group(3).split(",")),
                )
            )
        for line in (raw.strip() for raw in body.splitlines()):
            check = _CHECK.search(line)
            if check:
                table.checks.append(check.group(1))
            composite = re.match(r"PRIMARY KEY \(([^)]*)\)", line)
            if composite:
                table.primary_key = tuple(c.strip() for c in composite.group(1).split(","))
                continue
            if line.startswith(("CONSTRAINT", "EXCLUDE")):
                continue
            for col in _COLUMN.finditer(line):
                attrs, kind = col.group("attrs"), col.group("type")
                numeric = re.match(r"numeric\((\d+),\s*(\d+)\)", kind)
                ref = re.search(r"REFERENCES (\w+) \((\w+)\)", attrs)
                geom = re.match(r"geometry\((\w+),\s*(\d+)\)", kind)
                if geom:
                    table.geometry_type, table.srid = geom.group(1), int(geom.group(2))
                if "PRIMARY KEY" in attrs:
                    table.primary_key = (col.group("name"),)
                table.columns[col.group("name")] = Column(
                    not_null="NOT NULL" in attrs or "PRIMARY KEY" in attrs,
                    numeric=(int(numeric.group(1)), int(numeric.group(2))) if numeric else None,
                    references=(ref.group(1), ref.group(2)) if ref else None,
                )
        tables[match.group(1)] = table
    return tables


def _rows(layer: LayerData) -> list[Row]:
    rows: list[Row] = [
        {c: (None if _missing(layer.columns[c][i]) else layer.columns[c][i]) for c in layer.columns}
        for i in range(layer.n_features)
    ]
    if layer.geometries is not None:
        for row, wkt in zip(rows, layer.geometries, strict=True):
            geom = shapely.from_wkt(wkt)
            if geom.geom_type == "Point" and geom.has_z:
                row["__z"] = geom.z
    return rows


def violations(layers: Sequence[LayerData]) -> list[str]:
    """Every PostGIS constraint the layers would break, as readable messages."""
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    codes = {
        t: {c.code for c in CodeListRepository().load().lists[n]} for t, n in CODE_TABLES.items()
    }
    by_name = {layer.name: layer for layer in layers}
    found: list[str] = []
    for layer in layers:
        table = tables.get(layer.name)
        if table is None:
            continue  # the loader would refuse it (UnknownLayerError) or skip it on purpose
        rows = _rows(layer)
        found += _structure(layer, table)
        found += _values(layer.name, table, rows)
        found += _keys(layer.name, table, rows)
        found += _references(layer.name, table, rows, by_name, codes)
        found += _composite_references(layer.name, table, rows, by_name)
        if layer.name == "dh_result_tbl":
            found += _one_original(layer.name, rows)
        found += _checks(layer.name, table, rows)
        if table.no_overlap:
            found += _overlaps(layer.name, rows)
    return found


def _structure(layer: LayerData, table: Table) -> list[str]:
    found = [
        f"{layer.name}: column {c!r} does not exist"
        for c in layer.columns
        if c not in table.columns
    ]
    for name, col in table.columns.items():
        if col.not_null and name not in layer.columns and name != "geom":
            found.append(f"{layer.name}: required column {name!r} is not supplied")
    if table.srid is not None and layer.epsg != table.srid:
        found.append(f"{layer.name}: SRID {layer.epsg} is not {table.srid}")
    if (table.srid is None) != (layer.geometries is None):
        found.append(f"{layer.name}: geometry presence differs from the DDL")
    elif table.geometry_type is not None:
        have = layer.geometry_type.replace(" ", "").lower()
        if have != table.geometry_type.lower():
            found.append(
                f"{layer.name}: geometry type {layer.geometry_type!r} is not {table.geometry_type}"
            )
    return found


def _values(name: str, table: Table, rows: list[Row]) -> list[str]:
    found: list[str] = []
    for i, row in enumerate(rows):
        for col, value in row.items():
            spec = table.columns.get(col)
            if spec is None:
                continue
            if value is None:
                if spec.not_null:
                    found.append(f"{name}[{i}].{col}: NULL in a NOT NULL column")
            elif spec.numeric and isinstance(value, int | float):
                precision, scale = spec.numeric
                if abs(value) >= 10 ** (precision - scale):
                    found.append(f"{name}[{i}].{col}: {value} overflows numeric{spec.numeric}")
    return found


def _keys(name: str, table: Table, rows: list[Row]) -> list[str]:
    if not table.primary_key:
        return []
    keys = [tuple(row.get(c) for c in table.primary_key) for row in rows]
    return [
        f"{name}: duplicate primary key {table.primary_key} = {key}"
        for key in duplicate_keys(keys)  # the rule that `pgm standards check` runs (STD-PK)
    ]


def _references(
    name: str,
    table: Table,
    rows: list[Row],
    layers: dict[str, LayerData],
    codes: dict[str, set[str]],
) -> list[str]:
    found: list[str] = []
    for col, spec in table.columns.items():
        if spec.references is None or not rows or col not in rows[0]:
            continue
        parent, parent_col = spec.references
        if parent in codes:
            allowed = codes[parent]
        elif parent in layers:
            allowed = set(layers[parent].columns[parent_col])
        else:
            found.append(f"{name}.{col}: parent table {parent} is not loaded")
            continue
        for value in sorted({r[col] for r in rows if r[col] is not None} - allowed, key=str):
            found.append(f"{name}.{col}: {value!r} has no parent in {parent}")
    return found


def _composite_references(
    name: str, table: Table, rows: list[Row], layers: dict[str, LayerData]
) -> list[str]:
    found: list[str] = []
    for columns, parent, parent_columns in table.composite_references:
        if parent not in layers:
            found.append(f"{name}.{columns}: parent table {parent} is not loaded")
            continue
        present = set(zip(*(layers[parent].columns[c] for c in parent_columns), strict=True))
        for key in sorted({tuple(r.get(c) for c in columns) for r in rows} - present, key=str):
            if None not in key:  # a NULL part makes the key unchecked in SQL (MATCH SIMPLE)
                found.append(f"{name}.{columns}: {key} has no parent in {parent}")
    return found


def _one_original(name: str, rows: list[Row]) -> list[str]:
    """``uq_result_one_original``: a sample has at most one original result per element."""
    seen: set[tuple[object, object]] = set()
    found: list[str] = []
    for row in rows:
        if row.get("result_type") != "original":
            continue
        key = (row.get("sample_id"), row.get("element"))
        if key in seen:
            found.append(f"{name}: a second original result for {key}")
        seen.add(key)
    return found


def _checks(name: str, table: Table, rows: list[Row]) -> list[str]:
    found: list[str] = []
    for expression in table.checks:
        predicate = check_predicate(expression)
        for i, row in enumerate(rows):
            if predicate(row) is False:
                found.append(f"{name}[{i}]: CHECK ({expression}) fails for {row}")
    return found


def _overlaps(name: str, rows: list[Row]) -> list[str]:
    by_hole: dict[object, list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        lo, hi = row.get("from_m"), row.get("to_m")
        if not isinstance(lo, int | float) or not isinstance(hi, int | float):
            continue  # reported by the NOT NULL rule
        by_hole[row["hole_id"]].append((float(lo), float(hi)))
    found: list[str] = []
    for hole, spans in by_hole.items():
        spans.sort()
        for (a0, a1), (b0, b1) in itertools.pairwise(spans):
            if b0 < a1:  # numrange '[)': touching intervals are fine
                found.append(f"{name}: hole {hole} intervals {a0}-{a1} and {b0}-{b1} overlap")
    return found


# --- the published layers -------------------------------------------------------------------------


def test_the_ddl_parser_finds_every_table_and_rule() -> None:
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    assert {"dh_collar_pt3d", "dh_sample_tbl", "dh_lithology_tbl", "dh_survey_tbl"} <= set(tables)
    assert tables["dh_sample_tbl"].primary_key == ("sample_id",)
    assert tables["dh_sample_tbl"].no_overlap
    assert tables["dh_lithology_tbl"].no_overlap
    assert tables["dh_lithology_tbl"].primary_key == ("hole_id", "from_m")
    assert tables["dh_collar_pt3d"].srid == 9490
    assert tables["dh_collar_pt3d"].geometry_type == "PointZ"  # AC60
    assert tables["dh_sample_tbl"].columns["hole_id"].references == ("dh_collar_pt3d", "hole_id")
    assert tables["dh_collar_pt3d"].columns["max_depth_m"].numeric == (8, 2)
    assert tables["dh_result_tbl"].columns["value"].not_null is False
    assert tables["dh_seqcu_tbl"].columns["sample_id"].references == ("dh_sample_tbl", "sample_id")
    assert tables["dh_dispatch_tbl"].primary_key == ("sample_id", "batch_id")
    assert tables["dh_result_tbl"].primary_key == ("result_id",)
    assert tables["dh_result_tbl"].columns["result_type"].references == (
        "std_result_type",
        "code",
    )
    assert tables["dh_result_tbl"].composite_references == [
        (("sample_id", "batch_id"), "dh_dispatch_tbl", ("sample_id", "batch_id"))
    ]
    assert tables["dh_extract_table_tbl"].primary_key == ("extract_name", "table_file")


def test_every_table_of_the_ddl_is_loaded_or_a_code_list() -> None:
    tables = set(parse_schema(SCHEMA.read_text(encoding="utf-8")))
    assert tables == set(CODE_TABLES) | set(LOAD_ORDER)


def test_every_check_of_the_ddl_is_parsed_and_translates_to_python() -> None:
    """A CHECK the parser misses would never be mirrored: count them against the raw text."""
    raw = re.sub(r"--[^\n]*", "", SCHEMA.read_text(encoding="utf-8"))
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    parsed = [c for t in tables.values() for c in t.checks]
    assert len(parsed) == len(re.findall(r"CHECK \(", raw)) >= 50
    for expression in parsed:
        check_predicate(expression)  # compiles
    assert translate_check("x BETWEEN 0 AND 100") == "(0 <= x <= 100)"
    assert translate_check("a IS NULL OR a IN ('f', 'c')") == "(a is None) or a in ('f', 'c')"
    assert translate_check("a >= 0 AND a < 360") == "a >= 0 and a < 360"
    assert translate_check("length(sha256) = 64") == "len(sha256) == 64"
    assert (
        translate_check("abs(ST_Z(geom) - elevation_m) < 0.01") == "abs(__z - elevation_m) < 0.01"
    )


def test_the_five_exclusion_constraints() -> None:
    """Lithology, assay, alteration, core-run and density intervals cannot overlap (AC60)."""
    text = SCHEMA.read_text(encoding="utf-8")
    assert len(re.findall(r"EXCLUDE USING gist", text)) == 5
    tables = parse_schema(text)
    assert {n for n, t in tables.items() if t.no_overlap} == {
        "dh_lithology_tbl",
        "dh_sample_tbl",
        "dh_alteration_tbl",
        "dh_recovery_tbl",
        "dh_density_tbl",
    }


def test_published_layers_satisfy_every_postgis_constraint(
    gis_workspace: GisWorkspace, full_layers: list[LayerData]
) -> None:
    names = {layer.name for layer in full_layers}
    assert set(LOAD_ORDER) <= names, sorted(set(LOAD_ORDER) - names)
    _, rejected = gc.build_layer_builder(gis_workspace.settings).execute(gis_workspace.crs)
    assert rejected == {}
    assert violations(full_layers) == []


def test_the_raw_database_would_have_been_rejected_by_postgis(gis_workspace: GisWorkspace) -> None:
    """Regression: the raw records (duplicate sample ids and more) must trip the parity rules."""
    s = gis_workspace.settings
    raw_layers, _ = BuildProjectLayers(
        raw_repository(s),
        CsvCompositeSource(s.paths.processed_dir),
        gc.build_surface_store(s),
        gc.build_transform(s),
        s.gis.crs.utm_epsg,
        s.gis.geodb.trace_step_m,
    ).execute(gis_workspace.crs)
    found = violations(raw_layers)
    assert any("duplicate primary key ('sample_id',)" in v for v in found), found[:5]


def test_standards_keys_are_the_ddl_primary_keys() -> None:
    """``layer_keys.csv`` (the STD-PK rule) lists the primary keys of the core layer tables."""
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    ddl = {n: t.primary_key for n, t in tables.items() if not n.startswith("std_")}
    # dh_assay_tbl is a GeoPackage export that PostGIS replaces by the store tables and v_assay
    listed = {
        layer: key
        for layer, key in CodeListRepository().load().keys.items()
        if layer not in SKIPPED_LAYERS
    }
    assert listed.items() <= ddl.items()
    assert {"dh_sample_tbl", "dh_dispatch_tbl", "dh_result_tbl"} <= set(listed)


def test_the_sql_files_are_sent_without_parameters_so_they_hold_no_percent_sign() -> None:
    for name in ("schema.sql", *EXTENSION_FILES):
        text = (SQL_DIR / name).read_text(encoding="utf-8")
        assert "%" not in text, f"{name}: the driver would read it as a placeholder"


def test_no_password_in_any_sql_file() -> None:
    """AC59: roles are NOLOGIN groups; logins and passwords are created outside the repository."""
    for name in ("schema.sql", *EXTENSION_FILES):
        text = (SQL_DIR / name).read_text(encoding="utf-8")
        assert not re.search(r"(?i)password\s+'", text), name
    assert "NOLOGIN" in (SQL_DIR / "roles.sql").read_text(encoding="utf-8")


def test_the_srid_9490_definition_states_its_datum_step_and_pyproj_agrees() -> None:
    """AC60: the +towgs84 term is explicit, and pyproj given that string gives the pipeline's result.

    The pipeline moves between UTM and SRGI2013 longitude and latitude without a datum shift
    (PyprojCrsChain.utm_to_geographic). The definition inserted into spatial_ref_sys must say the
    same thing, so that PostGIS's ST_Transform and the pipeline measure the same areas.
    """
    text = SCHEMA.read_text(encoding="utf-8")
    proj4 = re.search(r"'(\+proj=utm[^']*)'", text)
    assert proj4 is not None
    assert "+towgs84=0,0,0,0,0,0,0" in proj4.group(1)
    assert "TOWGS84[0,0,0,0,0,0,0]" in text
    e, n = 790000.0, 9540000.0
    stated = pyproj.Transformer.from_crs(
        pyproj.CRS.from_proj4(proj4.group(1)), "EPSG:4326", always_xy=True
    )
    null_step = pyproj.Transformer.from_crs(
        pyproj.CRS.from_proj4("+proj=utm +zone=50 +south +ellps=WGS84 +units=m +no_defs"),
        "EPSG:4326",
        always_xy=True,
    )
    lon, lat = stated.transform(e, n)
    lon0, lat0 = null_step.transform(e, n)
    metres = 111_000.0 * math.hypot(lon - lon0, lat - lat0)
    assert metres < 1e-3, metres  # the stated null step is the null step


# --- the rules themselves -------------------------------------------------------------------------


def _table(name: str, **columns: Sequence[object]) -> LayerData:
    return LayerData(name=name, geometry_type="", epsg=None, columns=columns)


def _collar(*hole_ids: str) -> LayerData:
    n = len(hole_ids)
    return LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point Z",
        epsg=9490,
        columns={
            "hole_id": list(hole_ids),
            "hole_type": ["DD"] * n,
            "x_mine": [0.0] * n,
            "y_mine": [0.0] * n,
            "rl_m": [1000.0] * n,
            "elevation_m": [0.0] * n,
            "max_depth_m": [100.0] * n,
            "drilled_on": [None] * n,
            "precollar_m": [0.0] * n,
            "plan_azimuth_deg": [None] * n,
            "plan_dip_deg": [None] * n,
            "survey_confidence": ["HIGH"] * n,
        },
        geometries=[wkt_point(0.0, 0.0, 0.0)] * n,
    )


def _assay(
    sample_ids: Sequence[str], hole_ids: Sequence[str], spans: Sequence[tuple[float, float]]
) -> LayerData:
    """The sample table (the tests below keep the name of the table they used to build)."""
    n = len(sample_ids)
    return _table(
        "dh_sample_tbl",
        sample_id=list(sample_ids),
        hole_id=list(hole_ids),
        from_m=[a for a, _ in spans],
        to_m=[b for _, b in spans],
        sample_status=["ASSAYED"] * n,
    )


def _store(
    sample_ids: Sequence[str],
    results: Sequence[tuple[str, str, str, str, float | None]],
) -> list[LayerData]:
    """Dispatch and result tables: ``results`` are (result_id, sample, element, type, value)."""
    dispatch = _table(
        "dh_dispatch_tbl",
        sample_id=list(sample_ids),
        batch_id=["B1"] * len(sample_ids),
        laboratory=["LFN"] * len(sample_ids),
    )
    n = len(results)
    result = _table(
        "dh_result_tbl",
        result_id=[r[0] for r in results],
        sample_id=[r[1] for r in results],
        element=[r[2] for r in results],
        value=[r[4] for r in results],
        value_flag=["ok"] * n,
        unit=["pct" if r[2] == "cu" else "ppm" for r in results],
        detection_limit=[0.001] * n,
        batch_id=["B1"] * n,
        result_type=[r[3] for r in results],
        qc_status=["accepted"] * n,
    )
    return [dispatch, result]


def test_a_consistent_layer_set_passes() -> None:
    layers = [_collar("H1"), _assay(["S1", "S2"], ["H1", "H1"], [(0.0, 2.0), (2.0, 4.0)])]
    assert violations(layers) == []


def test_the_rules_catch_each_class_of_defect() -> None:
    cases = {
        "duplicate primary key": _assay(["S1", "S1"], ["H1", "H1"], [(0.0, 2.0), (2.0, 4.0)]),
        "CHECK (from_m < to_m)": _assay(["S1"], ["H1"], [(4.0, 2.0)]),
        "overlap": _assay(["S1", "S2"], ["H1", "H1"], [(0.0, 3.0), (2.0, 4.0)]),
        "has no parent in dh_collar_pt3d": _assay(["S1"], ["H9"], [(0.0, 2.0)]),
        "overflows": _assay(["S1"], ["H1"], [(0.0, 1.0e9)]),
    }
    for expected, assay in cases.items():
        found = violations([_collar("H1"), assay])
        assert any(expected in v for v in found), (expected, found)
    bad_code = _table(
        "dh_lithology_tbl",
        hole_id=["H1"],
        from_m=[0.0],
        to_m=[1.0],
        lith_code=["XXX"],
        weathering=["HYP"],
    )
    assert any(
        "'XXX' has no parent in std_lithology" in v for v in violations([_collar("H1"), bad_code])
    )
    wrong_srid = LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point Z",
        epsg=4326,
        columns=dict(_collar("H1").columns),
        geometries=[wkt_point(0.0, 0.0, 0.0)],
    )
    assert any("SRID 4326 is not 9490" in v for v in violations([wrong_srid]))
    survey = _table(
        "dh_survey_tbl",
        hole_id=["H1", "H1"],
        depth_m=[0.0, 0.0],
        azimuth_deg=[360.0, 10.0],
        dip_deg=[-60.0, -95.0],
        source=["measured", "measured"],
    )
    found = violations([_collar("H1"), survey])
    assert any("azimuth_deg" in v for v in found)
    assert any("dip_deg" in v for v in found)
    assert any("duplicate primary key" in v for v in found)
    null_depth = _table(
        "dh_survey_tbl",
        hole_id=["H1"],
        depth_m=[None],
        azimuth_deg=[0.0],
        dip_deg=[-60.0],
        source=["measured"],
    )
    assert any("NULL in a NOT NULL" in v for v in violations([_collar("H1"), null_depth]))


def test_collars_must_be_point_z_and_their_z_must_equal_the_elevation() -> None:
    """AC60: a flat collar layer, or a Z that disagrees with elevation_m, is refused."""
    flat = LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point",
        epsg=9490,
        columns=dict(_collar("H1").columns),
        geometries=[wkt_point(0.0, 0.0)],
    )
    assert any("is not PointZ" in v for v in violations([flat]))
    columns = dict(_collar("H1").columns) | {"elevation_m": [5.0]}
    off = LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point Z",
        epsg=9490,
        columns=columns,
        geometries=[wkt_point(0.0, 0.0, 0.0)],
    )
    assert any("abs(ST_Z(geom) - elevation_m) < 0.01" in v for v in violations([off]))


def test_status_and_flag_columns_only_take_the_listed_values() -> None:
    """AC60: CHECK lists on the assay flags and statuses, the survey source, density method."""
    sample = _assay(["S1"], ["H1"], [(0.0, 2.0)])
    dispatch, result = _store(["S1"], [("R1", "S1", "cu", "original", 0.1)])
    columns = dict(result.columns) | {
        "value_flag": ["maybe"],
        "qc_status": ["pending"],
        "unit": ["wt"],
        "element": ["zn"],
    }
    layer = LayerData(name="dh_result_tbl", geometry_type="", epsg=None, columns=columns)
    found = violations([_collar("H1"), sample, dispatch, layer])
    for column in ("value_flag", "qc_status", "unit", "element"):
        assert any(column in v and "fails" in v for v in found), (column, found)
    survey = _table(
        "dh_survey_tbl",
        hole_id=["H1"],
        depth_m=[0.0],
        azimuth_deg=[0.0],
        dip_deg=[-60.0],
        source=["guess"],
    )
    assert any("source IN" in v for v in violations([_collar("H1"), survey]))
    unknown = LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point Z",
        epsg=9490,
        columns=dict(_collar("H1").columns) | {"survey_confidence": ["MEDIUM"]},
        geometries=[wkt_point(0.0, 0.0, 0.0)],
    )
    assert any("'MEDIUM' has no parent in std_confidence" in v for v in violations([unknown]))


def test_result_detection_limits_must_be_positive() -> None:
    sample = _assay(["S1"], ["H1"], [(0.0, 2.0)])
    dispatch, result = _store(["S1"], [("R1", "S1", "cu", "original", 0.1)])
    columns = dict(result.columns) | {"detection_limit": [0.0]}
    layer = LayerData(name="dh_result_tbl", geometry_type="", epsg=None, columns=columns)
    assert any(
        "detection_limit > 0" in v for v in violations([_collar("H1"), sample, dispatch, layer])
    )


def test_the_store_tables_are_checked_against_each_other() -> None:
    """ADR-0031: results need a dispatch, the unit follows the element, one original per element."""
    sample = _assay(["S1", "S2"], ["H1", "H1"], [(0.0, 2.0), (2.0, 4.0)])
    base = [_collar("H1"), sample]
    dispatch, result = _store(
        ["S1", "S2"],
        [
            ("R1", "S1", "cu", "original", 0.5),
            ("R2", "S1", "au", "original", 0.2),
            ("R3", "S2", "cu", "original", 0.4),
            ("R4", "S2", "cu", "reassay", 0.41),
            ("R5", "S2", "cu", "umpire", 0.42),
        ],
    )
    assert violations([*base, dispatch, result]) == []
    # a result of a batch the sample was never sent to
    stray = LayerData(
        name="dh_result_tbl",
        geometry_type="",
        epsg=None,
        columns=dict(result.columns) | {"batch_id": ["B1", "B1", "B1", "B9", "B1"]},
    )
    found = violations([*base, dispatch, stray])
    assert any("('S2', 'B9') has no parent in dh_dispatch_tbl" in v for v in found), found
    # a second original of the same element
    twice = _store(
        ["S1"],
        [("R1", "S1", "cu", "original", 0.5), ("R9", "S1", "cu", "original", 0.6)],
    )
    found = violations([_collar("H1"), sample, *twice])
    assert any("a second original result" in v for v in found), found
    # a unit that does not belong to the element, an unknown result type, a negative value
    odd = LayerData(
        name="dh_result_tbl",
        geometry_type="",
        epsg=None,
        columns=dict(result.columns)
        | {
            "unit": ["ppm", "ppm", "pct", "pct", "pct"],
            "result_type": ["original", "original", "original", "guess", "umpire"],
            "value": [0.5, 0.2, -1.0, 0.41, 0.42],
        },
    )
    found = violations([*base, dispatch, odd])
    assert any("ck_result_unit" in v or "element = 'cu' AND unit" in v for v in found), found
    assert any("'guess' has no parent in std_result_type" in v for v in found), found
    assert any("value >= 0" in v for v in found), found
    # a dispatch of a sample that does not exist
    orphan = _table("dh_dispatch_tbl", sample_id=["S7"], batch_id=["B1"], laboratory=["LFN"])
    assert any("'S7' has no parent in dh_sample_tbl" in v for v in violations([*base, orphan]))


def test_the_rules_cover_the_core_and_chemistry_tables() -> None:
    """Recovery bounds, density sign and overlap, alteration codes and sample parents."""
    assay = _assay(["S1"], ["H1"], [(0.0, 2.0)])
    base = [_collar("H1"), assay]
    runs = _table(
        "dh_recovery_tbl",
        hole_id=["H1", "H1"],
        from_m=[0.0, 2.0],
        to_m=[3.0, 5.0],
        recovery_pct=[104.0, 90.0],
        rqd_pct=[80.0, 70.0],
    )
    found = violations([*base, runs])
    assert any("recovery_pct BETWEEN 0 AND 100" in v for v in found), found
    assert any("overlap" in v for v in found), found
    density = _table(
        "dh_density_tbl",
        hole_id=["H1"],
        from_m=[0.0],
        to_m=[0.3],
        density_t_m3=[-2.6],
        method=["ARCH"],
    )
    assert any("density_t_m3 > 0" in v for v in violations([*base, density]))
    overlapping = _table(
        "dh_density_tbl",
        hole_id=["H1", "H1"],
        from_m=[0.0, 0.2],
        to_m=[0.3, 0.5],
        density_t_m3=[2.6, 2.7],
        method=["ARCH", "ARCH"],
    )
    assert any("overlap" in v for v in violations([*base, overlapping]))  # AC60: density too
    alteration = _table(
        "dh_alteration_tbl", hole_id=["H1"], from_m=[0.0], to_m=[3.0], alt_code=["XXX"]
    )
    assert any(
        "'XXX' has no parent in std_alteration" in v for v in violations([*base, alteration])
    )
    seqcu = _table(
        "dh_seqcu_tbl", sample_id=["S9"], cu_t_pct=[0.5], cu_as_pct=[0.1], cu_cn_pct=[0.1]
    )
    assert any("'S9' has no parent in dh_sample_tbl" in v for v in violations([*base, seqcu]))


def test_extract_hashes_must_be_sha256_length() -> None:
    bad = _table(
        "dh_extract_tbl",
        extract_name=["E1"],
        version=[1],
        extract_date=[None],
        sha256=["abc"],
        n_holes=[1],
        n_assays=[1],
        n_low_confidence_holes=[0],
    )
    assert any("length(sha256) = 64" in v for v in violations([bad]))
