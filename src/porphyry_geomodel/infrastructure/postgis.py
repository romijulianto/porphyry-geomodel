"""``PostgisLoader``: creates the geoscience schema and loads ``LayerData`` into PostGIS.

Optional adapter (extra ``postgis``: SQLAlchemy and psycopg). The same layers that go to the
GeoPackage are loaded here, so the two stores share one schema (``sql/postgis/schema.sql``).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, text

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository

SCHEMA = "geodb"
SCHEMA_FILE = Path(__file__).resolve().parents[3] / "sql" / "postgis" / "schema.sql"
# Parents first: foreign keys need the collar (and the code lists) to exist.
LOAD_ORDER = (
    "dh_collar_pt",
    "dh_trace_ln3d",
    "dh_survey_tbl",
    "dh_lithology_tbl",
    "dh_assay_tbl",
    "dh_alteration_tbl",
    "dh_recovery_tbl",
    "dh_density_tbl",
    "dh_seqcu_tbl",
    "dh_multielement_tbl",
    "dh_composite_pt3d",
    "dh_legacycollar_pt",
    "geochem_soil_pt",
    "geochem_rockchip_pt",
    "geophys_mag_pt",
)
CODE_TABLES = {
    "std_lithology": "lithology",
    "std_weathering": "weathering",
    "std_alteration": "alteration",
    "std_sample_type": "sample_type",
    "std_hole_type": "hole_type",
}


class PostgisLoader:
    """Create the schema, load code lists and layers, and drop everything again."""

    def __init__(self, dsn: str, schema_file: Path = SCHEMA_FILE) -> None:
        """``dsn`` is a SQLAlchemy URL (``postgresql+psycopg://...``) read from the environment."""
        self._engine: Engine = create_engine(dsn, future=True)
        self._schema_file = schema_file

    @property
    def engine(self) -> Engine:
        """The SQLAlchemy engine (for ad-hoc queries in tests and notebooks)."""
        return self._engine

    def reset(self) -> None:
        """Drop the ``geodb`` schema (only this schema; other schemas are never touched)."""
        with self._engine.begin() as con:
            con.exec_driver_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")

    def create_schema(self) -> None:
        """Run ``schema.sql`` and load the code lists."""
        sql = self._schema_file.read_text(encoding="utf-8")
        with self._engine.begin() as con:
            con.exec_driver_sql(sql)
            con.exec_driver_sql(f"SET search_path TO {SCHEMA}, public")
            for table, name in CODE_TABLES.items():
                con.execute(text(f"DELETE FROM {table}"))
                rows = [
                    {"code": c.code, "description": c.description}
                    for c in CodeListRepository().load().lists[name]
                ]
                con.execute(
                    text(f"INSERT INTO {table} (code, description) VALUES (:code, :description)"),
                    rows,
                )

    def load(self, layers: Sequence[LayerData]) -> dict[str, int]:
        """Insert each known layer; unknown layers (no table in the schema) are skipped."""
        by_name = {layer.name: layer for layer in layers}
        counts: dict[str, int] = {}
        with self._engine.begin() as con:
            con.exec_driver_sql(f"SET search_path TO {SCHEMA}, public")
            for name in LOAD_ORDER:
                layer = by_name.get(name)
                if layer is not None:
                    counts[name] = self._insert(con, layer)
        return counts

    @staticmethod
    def _insert(con: Any, layer: LayerData) -> int:
        cols = list(layer.columns)
        names = ", ".join(cols + (["geom"] if layer.geometries is not None else []))
        values = ", ".join(f":{c}" for c in cols)
        if layer.geometries is not None:
            values += f", ST_GeomFromText(:wkt, {layer.epsg})"
        statement = text(f"INSERT INTO {layer.name} ({names}) VALUES ({values})")
        rows: list[dict[str, object]] = []
        for i in range(layer.n_features):
            row: dict[str, object] = {c: layer.columns[c][i] for c in cols}
            if layer.geometries is not None:
                row["wkt"] = layer.geometries[i]
            rows.append(row)
        if rows:
            con.execute(statement, rows)
        return len(rows)
