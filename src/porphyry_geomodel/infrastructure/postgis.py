"""``PostgisLoader``: creates the geoscience schema and loads ``LayerData`` into PostGIS.

Optional adapter (extra ``postgis``: SQLAlchemy and psycopg). The same layers that go to the
GeoPackage are loaded here, so the two stores share one schema (``sql/postgis/schema.sql``).
Which layers are loaded, in which order, and which are left out on purpose (with the reason) is
decided by ``postgis_layers``; a layer on neither list raises ``UnknownLayerError``.

The SQL files run in this order: ``schema.sql`` (tables, constraints, indexes), ``audit.sql``
(audit columns and trigger), ``functions.sql``, ``views.sql`` and ``roles.sql`` (NOLOGIN roles and
their grants; no password anywhere in the repository).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, text

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.infrastructure.postgis_layers import (
    CODE_TABLES,
    EXTENSION_FILES,
    LOAD_ORDER,
    SCHEMA_FILE,
    SKIPPED_LAYERS,
    UnknownLayerError,
    plan_load,
)
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository

SCHEMA = "geodb"

__all__ = [
    "CODE_TABLES",
    "LOAD_ORDER",
    "SCHEMA",
    "SKIPPED_LAYERS",
    "PostgisLoader",
    "UnknownLayerError",
]


class PostgisLoader:
    """Create the schema, load code lists and layers, and drop everything again."""

    def __init__(self, dsn: str, schema_file: Path = SCHEMA_FILE) -> None:
        """``dsn`` is a SQLAlchemy URL (``postgresql+psycopg://...``) read from the environment."""
        self._engine: Engine = create_engine(dsn, future=True)
        self._schema_file = schema_file
        self.skipped: dict[str, str] = {}  # layers left out by the last ``load`` and why

    @property
    def engine(self) -> Engine:
        """The SQLAlchemy engine (for ad-hoc queries in tests and notebooks)."""
        return self._engine

    def reset(self) -> None:
        """Drop the ``geodb`` schema (only this schema; other schemas are never touched)."""
        with self._engine.begin() as con:
            con.exec_driver_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")

    def create_schema(self) -> None:
        """Run ``schema.sql``, load the code lists, then audit, functions, views and roles."""
        with self._engine.begin() as con:
            con.exec_driver_sql(self._schema_file.read_text(encoding="utf-8"))
            con.exec_driver_sql(f"SET search_path TO {SCHEMA}, public")
            for table, name in CODE_TABLES.items():
                rows = [
                    {"code": c.code, "description": c.description}
                    for c in CodeListRepository().load().lists[name]
                ]
                self._fill_codes(con, table, rows)
            for name in EXTENSION_FILES:
                path = self._schema_file.with_name(name)
                if path.exists():
                    con.exec_driver_sql(path.read_text(encoding="utf-8"))

    @staticmethod
    def _fill_codes(con: Any, table: str, rows: list[dict[str, str]]) -> None:
        con.execute(text(f"DELETE FROM {table}"))
        con.execute(
            text(f"INSERT INTO {table} (code, description) VALUES (:code, :description)"), rows
        )

    def load(self, layers: Sequence[LayerData]) -> dict[str, int]:
        """Insert every known layer (parents first); layers on the skip list are reported.

        Raises ``UnknownLayerError``, before anything is inserted, for a layer that is neither
        loaded nor on the skip list. ``skipped`` holds the skipped layers and the reasons.
        """
        to_load, self.skipped = plan_load(layers)
        counts: dict[str, int] = {}
        with self._engine.begin() as con:
            con.exec_driver_sql(f"SET search_path TO {SCHEMA}, public")
            for layer in to_load:
                counts[layer.name] = self._insert(con, layer)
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
