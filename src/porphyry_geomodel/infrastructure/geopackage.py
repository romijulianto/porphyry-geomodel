"""``GeoPackagePublisher``: writes ``LayerData`` to one project GeoPackage with layer metadata.

Every layer is stored with its EPSG code; the table ``meta_layer`` records, per layer, title,
source, CRS, creation date, the synthetic flag and the license (checked by ``pgm standards check``).
"""

import sqlite3
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import shapely

from porphyry_geomodel.application.gis_model import LayerData

META_LAYER = "meta_layer"
META_COLUMNS = [
    "layer_name",
    "title",
    "source",
    "crs_epsg",
    "created",
    "synthetic",
    "license",
    "geometry_type",
    "n_features",
    "vertical_datum",
]


def _tighten(series: pd.Series) -> pd.Series:
    """Give object columns holding only numbers (and missing values) a numeric dtype."""
    if series.dtype != object:
        return series
    present = series.dropna()
    if present.empty or any(isinstance(v, bool) for v in present):
        return series
    if all(isinstance(v, int) for v in present):
        return series.astype("Int64")
    if all(isinstance(v, int | float) for v in present):
        return series.astype("float64")
    return series


def _frame(layer: LayerData) -> pd.DataFrame | gpd.GeoDataFrame:
    df = pd.DataFrame({k: list(v) for k, v in layer.columns.items()})
    for name in df.columns:
        df[name] = _tighten(df[name])
    if layer.geometries is None:
        return df
    geometry = shapely.from_wkt(list(layer.geometries))
    return gpd.GeoDataFrame(df, geometry=geometry, crs=layer.epsg)


class GeoPackagePublisher:
    """Create or replace layers of a GeoPackage and keep ``meta_layer`` in step."""

    def __init__(self, path: Path, created: date | None = None) -> None:
        """``created`` defaults to today (metadata only, never used in computations)."""
        self._path = path
        self._created = (created or date.today()).isoformat()

    @property
    def path(self) -> Path:
        """The GeoPackage file."""
        return self._path

    def publish(self, layers: Sequence[LayerData]) -> None:
        """Write each layer (replacing one of the same name) and update the metadata table."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        for layer in layers:
            frame = _frame(layer)
            if isinstance(frame, gpd.GeoDataFrame):
                frame.to_file(self._path, layer=layer.name, driver="GPKG", index=False)
            else:
                pyogrio.write_dataframe(frame, self._path, layer=layer.name, driver="GPKG")
        self._write_contents_metadata(layers)
        self._upsert_meta(layers)

    def register_metadata(self, layers: Sequence[LayerData]) -> None:
        """Record title, source, CRS, date, synthetic flag and license for layers already written."""
        self._write_contents_metadata(layers)
        self._upsert_meta(layers)

    def _write_contents_metadata(self, layers: Sequence[LayerData]) -> None:
        with sqlite3.connect(self._path) as con:
            for layer in layers:
                con.execute(
                    "UPDATE gpkg_contents SET identifier = ?, description = ? WHERE table_name = ?",
                    (
                        layer.title or layer.name,
                        f"{layer.source}. License: {layer.license}",
                        layer.name,
                    ),
                )

    def _existing_meta(self) -> pd.DataFrame:
        if META_LAYER in pyogrio.list_layers(self._path)[:, 0]:
            return pyogrio.read_dataframe(self._path, layer=META_LAYER)
        return pd.DataFrame(columns=META_COLUMNS)

    def _upsert_meta(self, layers: Sequence[LayerData]) -> None:
        rows = pd.DataFrame(
            {
                "layer_name": [layer.name for layer in layers],
                "title": [layer.title for layer in layers],
                "source": [layer.source for layer in layers],
                "crs_epsg": pd.array([layer.epsg for layer in layers], dtype="Int64"),
                "created": self._created,
                "synthetic": [int(layer.synthetic) for layer in layers],
                "license": [layer.license for layer in layers],
                "geometry_type": [layer.geometry_type or "None" for layer in layers],
                "n_features": [layer.n_features for layer in layers],
                "vertical_datum": [layer.vertical_datum for layer in layers],
            }
        )
        old = self._existing_meta()
        if "vertical_datum" not in old.columns:
            old["vertical_datum"] = ""
        old = old[~old["layer_name"].isin(rows["layer_name"])]
        merged = pd.concat([old, rows], ignore_index=True) if len(old) else rows
        merged = merged.sort_values("layer_name").reset_index(drop=True)
        pyogrio.write_dataframe(merged[META_COLUMNS], self._path, layer=META_LAYER, driver="GPKG")

    def export_web(self, out_dir: Path, skip: Sequence[str] = ()) -> list[Path]:
        """Write every spatial layer as GeoJSON in EPSG:4326 (RFC 7946) for the web map."""
        out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for name, geometry_type in pyogrio.list_layers(self._path):
            if geometry_type is None or name in skip:
                continue
            frame = pyogrio.read_dataframe(self._path, layer=name)
            target = out_dir / f"{name}_wgs84.geojson"
            frame.to_crs(4326).to_file(target, driver="GeoJSON", COORDINATE_PRECISION=7)
            written.append(target)
        return written
