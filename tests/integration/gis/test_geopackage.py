"""AC16 / AC18: the project GeoPackage holds drillholes, geochemistry and geophysics."""

import json
import sqlite3
from pathlib import Path

import numpy as np
import pyogrio
import pytest
import rasterio
import yaml
from typer.testing import CliRunner

from porphyry_geomodel.infrastructure.csv_repository import (
    CuratedCsvRepository,
    CuratedDataMissingError,
)
from porphyry_geomodel.infrastructure.mag_grid import grid_magnetics
from porphyry_geomodel.interfaces import geomodel_container
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.cli import app
from porphyry_geomodel.interfaces.georeference import raw_repository
from tests.conftest import CI_SMALL, small_settings
from tests.integration.gis.conftest import GisWorkspace

EXPECTED = {
    "dh_collar_pt3d": "Point Z",
    "dh_trace_ln3d": "LineString Z",
    "dh_composite_pt3d": "Point Z",
    "dh_assay_tbl": None,
    "dh_lithology_tbl": None,
    "dh_survey_tbl": None,
    "dh_alteration_tbl": None,
    "dh_recovery_tbl": None,
    "dh_density_tbl": None,
    "dh_seqcu_tbl": None,
    "dh_multielement_tbl": None,
    "geochem_soil_pt": "Point",
    "geochem_rockchip_pt": "Point",
    "geophys_mag_pt": "Point",
    "dh_legacycollar_pt": "Point",
}


def test_all_layers_are_written_with_the_declared_geometry(gis_workspace: GisWorkspace) -> None:
    layers = dict(pyogrio.list_layers(gis_workspace.gpkg))
    for name, gtype in EXPECTED.items():
        assert name in layers, name
        assert layers[name] == gtype, name


def test_feature_counts_match_the_published_result(gis_workspace: GisWorkspace) -> None:
    for name, n in gis_workspace.result.counts.items():
        info = pyogrio.read_info(gis_workspace.gpkg, layer=name)
        assert info["features"] == n, name
    assert (
        gis_workspace.result.counts["dh_collar_pt3d"]
        == gis_workspace.result.counts["dh_trace_ln3d"]
    )


def test_the_curated_database_is_published_not_the_raw_one(gis_workspace: GisWorkspace) -> None:
    ws = gis_workspace
    raw = raw_repository(ws.settings).load()
    curated = CuratedCsvRepository(geomodel_container.curated_dir(ws.settings)).load()
    collars = pyogrio.read_dataframe(ws.gpkg, layer="dh_collar_pt3d")
    assays = pyogrio.read_dataframe(ws.gpkg, layer="dh_assay_tbl")
    assert set(collars["hole_id"]) == {c.hole_id for c in curated.collars}
    # spec 003 (AC50): a hole without a survey is no longer dropped; it keeps its planned
    # orientation and is published with survey_confidence LOW, which caps its classification
    assert len(collars) == len({c.hole_id for c in raw.collars})
    assert (collars["survey_confidence"] == "LOW").sum() == 1
    assert ws.result.rejected_holes == {}  # curation leaves no hole that fails integrity
    assert len(assays) == len(curated.assays)
    assert assays["sample_id"].is_unique  # the raw table carries injected duplicate sample ids
    # below-detection results keep their flag after the curated tables round-trip through CSV
    flagged = {a.sample_id for a in curated.assays if a.cu_flag.value == "below_detection"}
    published = set(assays.loc[assays["cu_flag"] == "below_detection", "sample_id"])
    assert published == flagged


def test_publishing_without_curated_data_explains_what_to_run(tmp_path: Path) -> None:
    with pytest.raises(CuratedDataMissingError, match="pgm curate"):
        gc.build_layer_builder(small_settings(tmp_path)).execute()
    config = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))
    config["paths"] = {
        key: str(tmp_path / name)
        for key, name in (
            ("raw_dir", "raw"),
            ("truth_dir", "truth"),
            ("processed_dir", "processed"),
            ("outputs_dir", "outputs"),
        )
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = CliRunner().invoke(app, ["gis", "--config", str(path)])
    assert result.exit_code == 2
    assert "pgm curate" in result.output


def test_every_spatial_layer_declares_its_epsg(gis_workspace: GisWorkspace) -> None:
    for name, gtype in EXPECTED.items():
        if gtype is None:
            continue
        crs = pyogrio.read_info(gis_workspace.gpkg, layer=name)["crs"]
        assert crs == "EPSG:9490", name
    with sqlite3.connect(gis_workspace.gpkg) as con:
        srs = dict(
            con.execute("SELECT table_name, srs_id FROM gpkg_contents WHERE data_type='features'")
        )
    assert set(srs.values()) == {9490}


def test_three_d_layers_carry_the_vertical_datum_in_the_metadata(
    gis_workspace: GisWorkspace,
) -> None:
    meta = pyogrio.read_dataframe(gis_workspace.gpkg, layer="meta_layer").set_index("layer_name")
    for name in ("dh_trace_ln3d", "dh_composite_pt3d"):
        text = str(meta.loc[name, "vertical_datum"])
        assert "EPSG:3855" in text
        assert "orthometric" in text


def test_meta_layer_has_the_required_metadata(gis_workspace: GisWorkspace) -> None:
    meta = pyogrio.read_dataframe(gis_workspace.gpkg, layer="meta_layer").set_index("layer_name")
    assert set(EXPECTED) <= set(meta.index)
    row = meta.loc["dh_collar_pt3d"]
    assert row["crs_epsg"] == 9490
    assert row["synthetic"] == 1
    assert "CC BY 4.0" in row["license"]
    assert row["title"]
    assert str(row["created"]).count("-") == 2


def test_republishing_replaces_a_layer_and_keeps_the_others(
    gis_workspace: GisWorkspace, tmp_path: Path
) -> None:
    layers, _ = gc.build_layer_builder(gis_workspace.settings).execute(gis_workspace.crs)
    publisher = gc.build_publisher(gis_workspace.settings)
    target = type(publisher)(tmp_path / "p.gpkg")
    target.publish(layers)
    target.publish([layers[0]])
    assert {n for n, _ in pyogrio.list_layers(target.path)} >= set(EXPECTED) | {"meta_layer"}
    meta = pyogrio.read_dataframe(target.path, layer="meta_layer")
    assert meta["layer_name"].is_unique


def test_collar_coordinates_follow_the_mine_grid_transform(gis_workspace: GisWorkspace) -> None:
    collars = pyogrio.read_dataframe(gis_workspace.gpkg, layer="dh_collar_pt3d")
    transform = gc.build_transform(gis_workspace.settings)
    x, y = transform.from_utm(collars.geometry.x.to_numpy(), collars.geometry.y.to_numpy())
    assert np.allclose(x, collars["x_mine"].to_numpy(), atol=0.01)
    assert np.allclose(y, collars["y_mine"].to_numpy(), atol=0.01)


def test_traces_start_at_the_collar_elevation(gis_workspace: GisWorkspace) -> None:
    traces = pyogrio.read_dataframe(gis_workspace.gpkg, layer="dh_trace_ln3d").set_index("hole_id")
    collars = pyogrio.read_dataframe(gis_workspace.gpkg, layer="dh_collar_pt3d").set_index(
        "hole_id"
    )
    for hole_id, geom in traces.geometry.items():
        assert geom.has_z
        assert geom.coords[0][2] == pytest.approx(collars.loc[hole_id, "elevation_m"], abs=0.01)
        assert geom.coords[-1][2] < geom.coords[0][2]  # holes go down


def test_web_export_is_geojson_in_wgs84(gis_workspace: GisWorkspace, tmp_path: Path) -> None:
    publisher = gc.build_publisher(gis_workspace.settings)
    written = publisher.export_web(tmp_path)
    assert {p.name for p in written} >= {
        "dh_collar_pt3d_wgs84.geojson",
        "dh_trace_ln3d_wgs84.geojson",
    }
    data = json.loads((tmp_path / "dh_collar_pt3d_wgs84.geojson").read_text(encoding="utf-8"))
    lon, lat = data["features"][0]["geometry"]["coordinates"][:2]
    assert 114.5 < lon < 115.5
    assert -2.5 < lat < -1.5
    assert not any(p.name.startswith("meta_") for p in written)


def test_magnetic_geotiff_declares_epsg_and_covers_the_survey(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    store = gc.build_surface_store(s)
    tif = gc.gis_dir(s) / "mag.tif"
    grid = grid_magnetics(
        store.magnetics(), gc.build_transform(s), 9490, s.gis.surface.mag.grid_cell_m, tif
    )
    with rasterio.open(tif) as src:
        assert src.crs.to_epsg() == 9490
        data = src.read(1, masked=True)
        assert (src.width, src.height) == (grid.nx, grid.ny)
    assert data.count() > 0.4 * data.size  # a rotated square fills ~55 % of its bounding box
    assert float(data.max() - data.min()) > 100.0  # the dipolar anomaly of the potassic core
