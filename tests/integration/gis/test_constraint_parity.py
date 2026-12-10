"""The published layers satisfy every rule that ``sql/postgis/schema.sql`` enforces (AC16).

PostGIS rejects a row that breaks a primary key, a foreign key, a ``CHECK``, an ``EXCLUDE`` or a
geometry SRID; the GeoPackage (SQLite) accepts all of them. These tests run the same rules on the
``LayerData`` that both stores consume, without a database, so a record that PostGIS would refuse
fails here and not first in CI. The primary keys, ``NOT NULL`` columns, numeric precisions,
foreign keys and SRIDs are read from the DDL itself; the ``CHECK`` and ``EXCLUDE`` rules are
mirrored by hand and tied to the DDL by ``test_every_ddl_check_is_mirrored``.
"""

import itertools
import math
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.application.publish_gis import BuildProjectLayers
from porphyry_geomodel.domain.standards import duplicate_keys
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace

SCHEMA = Path(__file__).resolve().parents[3] / "sql" / "postgis" / "schema.sql"
CODE_TABLES = {
    "std_lithology": "lithology",
    "std_weathering": "weathering",
    "std_alteration": "alteration",
    "std_sample_type": "sample_type",
    "std_hole_type": "hole_type",
}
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
    no_overlap: bool = False


_COLUMN = re.compile(
    r"(?P<name>\w+)\s+(?P<type>text|integer|date|numeric\(\d+,\s*\d+\)|geometry\(\w+,\s*\d+\))"
    r"(?P<attrs>[^,]*)"
)
# the CHECK rules of the DDL, as expression -> predicate on one row
CHECKS: dict[str, tuple[str, Callable[[Row], bool]]] = {
    "max_depth_m > 0": ("dh_collar_pt", lambda r: _num(r["max_depth_m"]) > 0),
    "n_assays >= 0": ("dh_trace_ln3d", lambda r: _num(r["n_assays"]) >= 0),
    "depth_m >= 0": ("dh_survey_tbl", lambda r: _num(r["depth_m"]) >= 0),
    "azimuth_deg >= 0 AND azimuth_deg < 360": (
        "dh_survey_tbl",
        lambda r: 0 <= _num(r["azimuth_deg"]) < 360,
    ),
    "dip_deg BETWEEN -90 AND 90": ("dh_survey_tbl", lambda r: -90 <= _num(r["dip_deg"]) <= 90),
    "from_m < to_m": ("*", lambda r: _num(r["from_m"]) < _num(r["to_m"])),
    "recovery_pct BETWEEN 0 AND 100": (
        "dh_recovery_tbl",
        lambda r: 0 <= _num(r["recovery_pct"]) <= 100,
    ),
    "rqd_pct BETWEEN 0 AND 100": ("dh_recovery_tbl", lambda r: 0 <= _num(r["rqd_pct"]) <= 100),
    "density_t_m3 > 0": ("dh_density_tbl", lambda r: _num(r["density_t_m3"]) > 0),
}
INTERVAL_TABLES = (
    "dh_lithology_tbl",
    "dh_assay_tbl",
    "dh_composite_pt3d",
    "dh_alteration_tbl",
    "dh_recovery_tbl",
    "dh_density_tbl",
)


class _UnknownError(Exception):
    """A CHECK operand is NULL: SQL evaluates the check to NULL, which passes (NOT NULL catches it)."""


def _num(value: object) -> float:
    if _missing(value):
        raise _UnknownError
    assert isinstance(value, int | float), value
    return float(value)


def _missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def parse_schema(text: str) -> dict[str, Table]:
    """Tables, keys, ``NOT NULL`` columns, precisions, foreign keys and SRIDs of the DDL."""
    tables: dict[str, Table] = {}
    text = text.replace("\r\n", "\n")  # a Windows checkout may convert the line endings
    for match in re.finditer(
        r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\);[ \t]*$", text, re.DOTALL | re.MULTILINE
    ):
        table = Table()
        body = re.sub(r"--[^\n]*", "", match.group(2))
        table.no_overlap = "EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m" in body
        for line in (raw.strip() for raw in body.splitlines()):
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
                srid = re.match(r"geometry\(\w+,\s*(\d+)\)", kind)
                if srid:
                    table.srid = int(srid.group(1))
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
    return [{c: layer.columns[c][i] for c in layer.columns} for i in range(layer.n_features)]


def violations(layers: Sequence[LayerData]) -> list[str]:
    """Every PostGIS constraint the layers would break, as readable messages."""
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    codes = CodeListRepository().load().lists
    by_name = {layer.name: layer for layer in layers}
    found: list[str] = []
    for layer in layers:
        table = tables.get(layer.name)
        if table is None:
            continue  # the loader skips layers without a table
        rows = _rows(layer)
        found += _structure(layer, table)
        found += _values(layer.name, table, rows)
        found += _keys(layer.name, table, rows)
        found += _references(layer.name, table, rows, by_name, codes)
        found += _checks(layer.name, rows)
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
    return found


def _values(name: str, table: Table, rows: list[Row]) -> list[str]:
    found: list[str] = []
    for i, row in enumerate(rows):
        for col, value in row.items():
            spec = table.columns.get(col)
            if spec is None:
                continue
            if _missing(value):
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
    codes: dict[str, tuple[object, ...]],
) -> list[str]:
    found: list[str] = []
    for col, spec in table.columns.items():
        if spec.references is None or not rows or col not in rows[0]:
            continue
        parent, parent_col = spec.references
        if parent in CODE_TABLES:
            allowed = {c.code for c in codes[CODE_TABLES[parent]]}  # type: ignore[attr-defined]
        elif parent in layers:
            allowed = set(layers[parent].columns[parent_col])
        else:
            found.append(f"{name}.{col}: parent table {parent} is not loaded")
            continue
        for value in sorted({r[col] for r in rows if not _missing(r[col])} - allowed, key=str):
            found.append(f"{name}.{col}: {value!r} has no parent in {parent}")
    return found


def _checks(name: str, rows: list[Row]) -> list[str]:
    found: list[str] = []
    for expression, (table, predicate) in CHECKS.items():
        if table not in (name, "*") or (table == "*" and name not in INTERVAL_TABLES):
            continue
        for i, row in enumerate(rows):
            try:
                ok = predicate(row)
            except (KeyError, _UnknownError):
                continue  # the column is not in this layer, or an operand is NULL
            if not ok:
                found.append(f"{name}[{i}]: CHECK ({expression}) fails for {row}")
    return found


def _overlaps(name: str, rows: list[Row]) -> list[str]:
    by_hole: dict[object, list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        if _missing(row["from_m"]) or _missing(row["to_m"]):
            continue  # reported by the NOT NULL rule
        by_hole[row["hole_id"]].append((_num(row["from_m"]), _num(row["to_m"])))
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
    assert {"dh_collar_pt", "dh_assay_tbl", "dh_lithology_tbl", "dh_survey_tbl"} <= set(tables)
    assert tables["dh_assay_tbl"].primary_key == ("sample_id",)
    assert tables["dh_assay_tbl"].no_overlap
    assert tables["dh_lithology_tbl"].no_overlap
    assert tables["dh_lithology_tbl"].primary_key == ("hole_id", "from_m")
    assert tables["dh_collar_pt"].srid == 32750
    assert tables["dh_assay_tbl"].columns["hole_id"].references == ("dh_collar_pt", "hole_id")
    assert tables["dh_collar_pt"].columns["max_depth_m"].numeric == (8, 2)
    assert tables["dh_assay_tbl"].columns["cu_pct"].not_null is False
    assert len(tables) == 20  # 5 code lists + 15 layer tables (5 of them added in spec 003)
    assert tables["dh_seqcu_tbl"].columns["sample_id"].references == ("dh_assay_tbl", "sample_id")


def test_published_layers_satisfy_every_postgis_constraint(gis_workspace: GisWorkspace) -> None:
    layers, rejected = gc.build_layer_builder(gis_workspace.settings).execute(gis_workspace.crs)
    names = {layer.name for layer in layers}
    assert {"dh_collar_pt", "dh_survey_tbl", "dh_lithology_tbl", "dh_assay_tbl"} <= names
    assert rejected == {}
    assert violations(layers) == []


def test_the_raw_database_would_have_been_rejected_by_postgis(gis_workspace: GisWorkspace) -> None:
    """Regression: the raw records (duplicate sample ids and more) must trip the parity rules."""
    s = gis_workspace.settings
    raw_layers, _ = BuildProjectLayers(
        CsvDrillholeRepository(s.paths.raw_dir),
        CsvCompositeSource(s.paths.processed_dir),
        gc.build_surface_store(s),
        gc.build_transform(s),
        s.gis.crs.utm_epsg,
        s.gis.geodb.trace_step_m,
    ).execute(gis_workspace.crs)
    found = violations(raw_layers)
    assert any("duplicate primary key ('sample_id',)" in v for v in found), found[:5]


def test_standards_keys_are_the_ddl_primary_keys() -> None:
    """``layer_keys.csv`` (the STD-PK rule) lists exactly the primary keys of the layer tables."""
    tables = parse_schema(SCHEMA.read_text(encoding="utf-8"))
    ddl = {n: t.primary_key for n, t in tables.items() if not n.startswith("std_")}
    assert dict(CodeListRepository().load().keys) == ddl


def test_every_ddl_check_is_mirrored() -> None:
    text = SCHEMA.read_text(encoding="utf-8")
    in_ddl = set(re.findall(r"CHECK \((.*)\)(?:,|\s*$)", text, re.MULTILINE))
    assert in_ddl == set(CHECKS), "update CHECKS in this test to mirror sql/postgis/schema.sql"
    # assay, lithology, alteration and core runs: see _overlaps
    assert len(re.findall(r"EXCLUDE USING gist", text)) == 4


# --- the rules themselves -------------------------------------------------------------------------


def _table(name: str, **columns: Sequence[object]) -> LayerData:
    return LayerData(name=name, geometry_type="", epsg=None, columns=columns)


def _collar(*hole_ids: str) -> LayerData:
    n = len(hole_ids)
    return LayerData(
        name="dh_collar_pt",
        geometry_type="Point",
        epsg=32750,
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
        geometries=[wkt_point(0.0, 0.0)] * n,
    )


def _assay(
    sample_ids: Sequence[str], hole_ids: Sequence[str], spans: Sequence[tuple[float, float]]
) -> LayerData:
    n = len(sample_ids)
    return _table(
        "dh_assay_tbl",
        sample_id=list(sample_ids),
        hole_id=list(hole_ids),
        from_m=[a for a, _ in spans],
        to_m=[b for _, b in spans],
        cu_pct=[0.1] * n,
        au_ppm=[0.1] * n,
        cu_flag=["ok"] * n,
        au_flag=["ok"] * n,
        batch_id=["B1"] * n,
        sample_status=["ASSAYED"] * n,
        qc_status=["accepted"] * n,
    )


def test_a_consistent_layer_set_passes() -> None:
    layers = [_collar("H1"), _assay(["S1", "S2"], ["H1", "H1"], [(0.0, 2.0), (2.0, 4.0)])]
    assert violations(layers) == []


def test_the_rules_catch_each_class_of_defect() -> None:
    cases = {
        "duplicate primary key": _assay(["S1", "S1"], ["H1", "H1"], [(0.0, 2.0), (2.0, 4.0)]),
        "CHECK (from_m < to_m)": _assay(["S1"], ["H1"], [(4.0, 2.0)]),
        "overlap": _assay(["S1", "S2"], ["H1", "H1"], [(0.0, 3.0), (2.0, 4.0)]),
        "has no parent in dh_collar_pt": _assay(["S1"], ["H9"], [(0.0, 2.0)]),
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
        name="dh_collar_pt",
        geometry_type="Point",
        epsg=4326,
        columns=dict(_collar("H1").columns),
        geometries=[wkt_point(0.0, 0.0)],
    )
    assert any("SRID 4326 is not 32750" in v for v in violations([wrong_srid]))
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


def test_the_rules_cover_the_core_and_chemistry_tables() -> None:
    """Recovery bounds, density sign, alteration codes, overlaps and sample parents (spec 003)."""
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
    alteration = _table(
        "dh_alteration_tbl", hole_id=["H1"], from_m=[0.0], to_m=[3.0], alt_code=["XXX"]
    )
    assert any(
        "'XXX' has no parent in std_alteration" in v for v in violations([*base, alteration])
    )
    seqcu = _table(
        "dh_seqcu_tbl", sample_id=["S9"], cu_t_pct=[0.5], cu_as_pct=[0.1], cu_cn_pct=[0.1]
    )
    assert any("'S9' has no parent in dh_assay_tbl" in v for v in violations([*base, seqcu]))
