"""``GeoPackageInspector`` adapter: layer structure, metadata rows and distinct values."""

import sqlite3
from pathlib import Path

import pyogrio

from porphyry_geomodel.application.gis_ports import LayerInfo

META_LAYER = "meta_layer"


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


class PyogrioInspector:
    """Reads GeoPackage structure with pyogrio and SQLite (read-only)."""

    def layers(self, path: Path) -> list[LayerInfo]:
        """Every layer with geometry type, EPSG and field names."""
        out = []
        for name, geometry_type in pyogrio.list_layers(path):
            info = pyogrio.read_info(path, layer=name)
            crs = info.get("crs")
            epsg: int | None = None
            if crs and str(crs).upper().startswith("EPSG:"):
                epsg = int(str(crs).split(":")[1])
            out.append(
                LayerInfo(
                    name=str(name),
                    geometry_type=None if geometry_type is None else str(geometry_type),
                    epsg=epsg if geometry_type is not None else None,
                    fields=tuple(str(f) for f in info["fields"]),
                    n_features=int(info["features"]),
                )
            )
        return out

    def metadata(self, path: Path) -> dict[str, dict[str, object]]:
        """Rows of ``meta_layer`` keyed by layer name."""
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as con:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (META_LAYER,)
            ).fetchone()
            if not exists:
                return {}
            cur = con.execute(f"SELECT * FROM {META_LAYER}")
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
            return {str(r["layer_name"]): r for r in rows}

    def distinct_values(self, path: Path, layer: str, field: str) -> set[str]:
        """Distinct non-empty values; identifiers are checked against the real schema first."""
        known = {n for n, _ in pyogrio.list_layers(path)}
        if layer not in known:
            raise ValueError(f"unknown layer {layer}")
        if field not in pyogrio.read_info(path, layer=layer)["fields"]:
            raise ValueError(f"unknown field {field} in {layer}")
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as con:
            rows = con.execute(
                f"SELECT DISTINCT {_quote(field)} FROM {_quote(layer)} "
                f"WHERE {_quote(field)} IS NOT NULL"
            ).fetchall()
        return {str(r[0]) for r in rows if str(r[0]) != ""}

    def key_values(
        self, path: Path, layer: str, fields: tuple[str, ...]
    ) -> list[tuple[object, ...]]:
        """Key tuples of the features whose key fields are all filled (identifiers are checked)."""
        known = {n for n, _ in pyogrio.list_layers(path)}
        if layer not in known:
            raise ValueError(f"unknown layer {layer}")
        existing = set(pyogrio.read_info(path, layer=layer)["fields"])
        for field in fields:
            if field not in existing:
                raise ValueError(f"unknown field {field} in {layer}")
        columns = ", ".join(_quote(f) for f in fields)
        filled = " AND ".join(f"{_quote(f)} IS NOT NULL" for f in fields)
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as con:
            rows = con.execute(f"SELECT {columns} FROM {_quote(layer)} WHERE {filled}").fetchall()
        return [tuple(r) for r in rows]
