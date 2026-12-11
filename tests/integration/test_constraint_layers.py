"""Constraint layers in the mine grid: four formats, read back against the UTM source (AC88)."""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyproj
import pytest
from shapely.geometry import Polygon

from porphyry_geomodel.application.export_mine_grid import ExportConstraints
from porphyry_geomodel.domain.constraint_layers import SourceFeature, SourceLayer
from porphyry_geomodel.infrastructure.interop.constraints import (
    CONSTRAINT_EXPORTERS,
    DXF_PREFIX,
    READERS,
    GeoPackageConstraintSource,
    ogr_features,
)
from porphyry_geomodel.infrastructure.synthetic.dtm import SyntheticDtm
from porphyry_geomodel.interfaces.georeference import build_mine_grid_definition, build_transform
from tests.conftest import small_config, small_settings

TOLERANCE_M = 1e-6


def _rect(e0: float, n0: float, e1: float, n1: float) -> np.ndarray:
    return np.array([(e0, n0), (e0, n1), (e1, n1), (e1, n0)], dtype=float)


class _Source:
    def __init__(self, settings) -> None:
        t = build_transform(settings)
        c = (t.utm_e0, t.utm_n0)
        self.layers = [
            SourceLayer(
                "PERMIT", "Permit", "permit_boundary_pl",
                (SourceFeature("IUP-1", "IUP-1", _rect(c[0] - 700, c[1] - 600, c[0] + 800, c[1] + 500)),),
            ),
            SourceLayer(
                "FOREST", "Forest", "land_forest_pl",
                (
                    SourceFeature("KH-01", "HPT", _rect(c[0] - 600, c[1] + 100, c[0] - 200, c[1] + 400)),
                    SourceFeature("KH-02", "HL", _rect(c[0] + 100, c[1] - 500, c[0] + 500, c[1] - 100)),
                ),
            ),
            SourceLayer("EMPTY", "Nothing", "x", ()),
        ]  # fmt: skip

    def load(self) -> list[SourceLayer]:
        return self.layers


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("constraints")
    settings = small_settings(base)
    definition = build_mine_grid_definition(settings)
    use_case = ExportConstraints(
        _Source(settings),
        SyntheticDtm(small_config()),
        build_transform(settings),
        [cls() for cls in CONSTRAINT_EXPORTERS],
        base / "constraints",
        {"name": definition.name, "file": "../mine_grid/mine_grid.json"},
        READERS,
    )
    results, layers = use_case.execute()
    return base / "constraints", results, layers, definition, _Source(settings).layers


def test_every_format_reads_back_within_the_tolerance(run) -> None:
    _, results, layers, _, _ = run
    assert {r.format_name for r in results} == {"dxf", "gocad-pline", "surpac", "omf"}
    assert [layer.name for layer in layers] == ["PERMIT", "FOREST"]  # the empty layer is left out
    for r in results:
        assert r.horizontal_error_m <= TOLERANCE_M, r
        assert r.vertical_error_m <= TOLERANCE_M, r
        assert r.n_layers == 2
        assert r.n_features == 3
        assert r.passed(TOLERANCE_M)


def test_z_is_the_dtm_level_in_the_mine_grid(run) -> None:
    _, _, layers, _, _ = run
    dtm = SyntheticDtm(small_config())
    for layer in layers:
        for f in layer.features:
            assert np.allclose(f.xyz[:, 2], dtm(f.xyz[:, 0], f.xyz[:, 1]), atol=1e-9)
            assert f.xyz[:, 2].min() > 500.0  # RL, not elevation: the offset is applied


def test_dxf_has_named_layers_and_gdal_reads_the_same_vertices(run) -> None:
    directory, _, layers, _, _ = run
    seen = ogr_features(directory / "dxf")
    assert set(seen) == {DXF_PREFIX + "PERMIT", DXF_PREFIX + "FOREST"}
    for layer in layers:
        got = seen[DXF_PREFIX + layer.name]
        assert len(got) == len(layer.features)
        for ring, f in zip(got, layer.features, strict=True):
            assert ring.shape == f.xyz.shape
            assert np.abs(ring - f.xyz).max() < TOLERANCE_M  # OGR sees X, Y and Z as written


def test_files_agree_with_the_proj_pipeline_to_a_millimetre(run) -> None:
    """Independent of the repository's transformation code: pyproj applies the published pipeline."""
    directory, _, _, definition, source = run
    pipe = pyproj.Transformer.from_pipeline(definition.proj_pipeline())
    ogr = ogr_features(directory / "dxf")
    for layer in source:
        if not layer.features:
            continue
        for ring, f in zip(ogr[DXF_PREFIX + layer.name], layer.features, strict=True):
            x, y, _ = pipe.transform(f.ring_utm[:, 0], f.ring_utm[:, 1], np.zeros(len(f.ring_utm)))
            assert np.abs(ring[:, 0] - x).max() < 1e-3
            assert np.abs(ring[:, 1] - y).max() < 1e-3


def test_sidecar_references_the_mine_grid_definition_and_lists_layers(run) -> None:
    directory, _, _, _, _ = run
    meta = json.loads((directory / "constraints.json").read_text(encoding="utf-8"))
    assert meta["mine_grid_definition"]["file"] == "../mine_grid/mine_grid.json"
    assert [layer["name"] for layer in meta["layers"]] == ["PERMIT", "FOREST"]
    assert {f["format"] for f in meta["formats"]} == {"dxf", "gocad-pline", "surpac", "omf"}
    assert all("read_back_by" in f for f in meta["formats"])


def test_closed_rings_in_every_format(run) -> None:
    directory, _, _, _, _ = run
    pl = (directory / "gocad-pline" / "FOREST.pl").read_text(encoding="utf-8")
    assert pl.count("GOCAD PLine 1") == 2
    assert pl.count("ILINE") == 2
    assert "SEG 4 1" in pl  # the last segment closes the ring
    strings = (directory / "surpac" / "FOREST.str").read_text(encoding="utf-8").splitlines()
    first = [ln for ln in strings if ln.startswith("2, ")]
    assert first[0].split(",")[1:4] == first[4].split(",")[1:4]  # first point repeated to close


def _gpkg(path: Path) -> None:
    sq = lambda e, n: Polygon([(e, n), (e + 10, n), (e + 10, n + 10), (e, n + 10)])  # noqa: E731
    gpd.GeoDataFrame({"permit_id": ["P"], "geometry": [sq(500000, 9780000)]}, crs=9490).to_file(
        path, layer="permit_boundary_pl", driver="GPKG"
    )
    gpd.GeoDataFrame(
        {
            "zone_id": ["RT-01", "RT-03"],
            "code": ["MIN", "PROT"],
            "geometry": [sq(500100, 9780000), sq(500200, 9780000)],
        },
        crs=9490,
    ).to_file(path, layer="land_spatialplan_pl", driver="GPKG")


def test_geopackage_source_splits_the_river_buffer_from_the_plan(tmp_path: Path) -> None:
    gpkg = tmp_path / "p.gpkg"
    _gpkg(gpkg)
    layers = {x.name: x for x in GeoPackageConstraintSource(gpkg, ["PROT"]).load()}
    assert list(layers) == ["PERMIT", "SPATIAL_PLAN", "RIVER_BUFFER"]
    assert [f.feature_id for f in layers["SPATIAL_PLAN"].features] == ["RT-01"]
    assert [f.feature_id for f in layers["RIVER_BUFFER"].features] == ["RT-03"]
    ring = layers["PERMIT"].features[0].ring_utm
    assert ring.shape == (4, 2)  # the closing vertex is dropped


def test_geopackage_source_refuses_a_polygon_with_a_hole(tmp_path: Path) -> None:
    gpkg = tmp_path / "h.gpkg"
    holed = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], [[(2, 2), (4, 2), (4, 4), (2, 4)]])
    gpd.GeoDataFrame({"permit_id": ["P"], "geometry": [holed]}, crs=9490).to_file(
        gpkg, layer="permit_boundary_pl", driver="GPKG"
    )
    with pytest.raises(ValueError, match="holes"):
        GeoPackageConstraintSource(gpkg).load()


def test_geopackage_source_refuses_another_crs(tmp_path: Path) -> None:
    gpkg = tmp_path / "c.gpkg"
    gpd.GeoDataFrame(
        {"permit_id": ["P"], "geometry": [Polygon([(0, 0), (1, 0), (1, 1)])]}, crs=4326
    ).to_file(gpkg, layer="permit_boundary_pl", driver="GPKG")
    with pytest.raises(ValueError, match="EPSG:9490"):
        GeoPackageConstraintSource(gpkg).load()
