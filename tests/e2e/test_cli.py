"""End-to-end: the pgm CLI runs synth, validate, qaqc and composite on the small config."""

import json
from pathlib import Path

import numpy as np
import yaml
from typer.testing import CliRunner

from porphyry_geomodel.infrastructure.interop.constraints import DxfConstraintExporter
from porphyry_geomodel.infrastructure.interop.dtm_files import AsciiGridExporter
from porphyry_geomodel.interfaces.cli import app
from tests.conftest import CI_SMALL

runner = CliRunner()


def _config(tmp_path: Path) -> Path:
    data = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))
    data["paths"] = {
        "raw_dir": str(tmp_path / "raw"),
        "truth_dir": str(tmp_path / "truth"),
        "processed_dir": str(tmp_path / "processed"),
        "outputs_dir": str(tmp_path / "outputs"),
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_pipeline_runs_end_to_end(tmp_path: Path) -> None:
    cfg = str(_config(tmp_path))
    result = runner.invoke(app, ["all", "--config", cfg])
    assert result.exit_code == 0, result.output
    for name in ("collar", "survey", "sample", "dispatch", "result", "lithology", "qc", "crm"):
        assert (tmp_path / "raw" / f"{name}.csv").exists()
    assert (tmp_path / "truth" / "true_field.npz").exists()
    assert (tmp_path / "outputs" / "validation" / "validation_report.md").exists()
    assert (tmp_path / "outputs" / "qaqc" / "duplicates.png").exists()
    assert (tmp_path / "processed" / "composites.csv").exists()
    assert "flagged batches" in result.output
    assert (tmp_path / "outputs" / "field" / "field_mapping_template.gpkg").exists()
    assert (tmp_path / "outputs" / "field" / "field_import_report.md").exists()
    assert "standards:" in result.output
    estimation = tmp_path / "outputs" / "estimation"
    assert (estimation / "resource_report.md").exists()
    assert (estimation / "variograms" / "variogram_models.csv").exists()
    # the curated density table sets the tonnage of the domains it samples well enough
    report = (estimation / "resource_report.md").read_text(encoding="utf-8")
    assert "Density by estimation domain" in report
    assert "| measured |" in report
    assert "estimate: done" in result.output
    # block model, contours, sections and the imported stock surface reach the GeoPackage
    import pyogrio

    gpkg = tmp_path / "outputs" / "gis" / "porphyry_geomodel.gpkg"
    layers = {str(n) for n, _ in pyogrio.list_layers(gpkg)}
    assert {"bm_block_pt3d", "geol_section_ln", "geol_stock_footprint_pl"} <= layers
    assert "geol_stock_contour_ln" in layers
    # AC57/AC58: the stock TIN is published, and every layer of the file is either loaded into
    # PostGIS or on the loader's skip list (a new layer that is neither fails here)
    from porphyry_geomodel.infrastructure.postgis_layers import LOAD_ORDER, SKIPPED_LAYERS

    assert "geol_stock_tin_pl3d" in layers
    # spec 004: the TIN that composites_near_stock measures against is the stock contact of the
    # geological model this run built, with a fault interpreted from the data (AC73), not a plane
    # or a dome taken from the generator

    model_dir = tmp_path / "outputs" / "model"
    fault = json.loads((model_dir / "model_validation.json").read_text("utf-8"))["fault"]
    assert fault["method"] == "derived"
    with np.load(model_dir / "surfaces" / "stock_contact.npz") as z:
        n_faces = len(z["faces"])
    tin = pyogrio.read_dataframe(gpkg, layer="geol_stock_tin_pl3d")
    assert 0.9 * n_faces <= len(tin) <= n_faces  # degenerate triangles only are dropped
    assert {"dh_crm_tbl", "dh_qc_tbl", "dh_query_tbl", "dh_extract_tbl"} <= layers
    assert layers - {"meta_layer"} <= set(LOAD_ORDER) | set(SKIPPED_LAYERS), sorted(
        layers - set(LOAD_ORDER) - set(SKIPPED_LAYERS)
    )
    blocks = pyogrio.read_dataframe(gpkg, layer="bm_block_pt3d")
    assert len(blocks) > 0
    assert (blocks["cu_ok_pct"] >= 0.1).all()
    assert (blocks.geometry.has_z).all()
    assert "0 violations" in result.output
    assert {"land_forest_pl", "land_parcel_pl", "permit_overlap_tbl"} <= layers
    assert (tmp_path / "outputs" / "permit" / "permit_overlaps.md").exists()
    assert (tmp_path / "outputs" / "crs" / "geodesy_report.md").exists()
    assert (tmp_path / "outputs" / "targets" / "success_rate.csv").exists()
    assert (tmp_path / "outputs" / "gis" / "geophys_mag_as.tif").exists()
    # spec 005 B: constraint layers and the DTM in the mine grid, and the grid definition (AC88-AC90)
    interop = tmp_path / "outputs" / "interop"
    assert "minegrid:" in result.output
    constraints = json.loads((interop / "constraints" / "constraints.json").read_text("utf-8"))
    names = [layer["name"] for layer in constraints["layers"]]
    assert {"PERMIT", "FOREST", "SPATIAL_PLAN", "RIVER_BUFFER", "NEIGHBOUR_IUP", "TARGETS"} == set(
        names
    )
    assert (interop / "dtm" / "ascii-grid" / "dtm.asc").exists()
    assert (interop / "mine_grid" / "mine_grid.json").exists()
    blocks = json.loads((interop / "block-csv" / "bukit-hijau_blocks.json").read_text("utf-8"))
    assert blocks["mine_grid_definition"]["file"] == "../mine_grid/mine_grid.json"
    assert "FAIL" not in (interop / "mine_grid_report.md").read_text(encoding="utf-8")
    # integration of workstreams A and B: the layers lie on the exported DTM grid, which has the
    # nodes of the model's ground surface (millimetre levels in the ASCII grid)
    grid = AsciiGridExporter().read_back(interop / "dtm" / "ascii-grid")
    for layer in DxfConstraintExporter().read_back(interop / "constraints" / "dxf"):
        for f in layer.features:
            assert np.abs(f.xyz[:, 2] - grid(f.xyz[:, :2])).max() < 2e-3, layer.name


def test_site_is_built_from_the_pipeline_outputs(tmp_path: Path) -> None:
    cfg = str(_config(tmp_path))
    assert runner.invoke(app, ["all", "--config", cfg]).exit_code == 0
    out = tmp_path / "site"
    result = runner.invoke(app, ["site", "--config", cfg, "--out", str(out)])
    assert result.exit_code == 0, result.output
    for page in ("index", "map", "viewer", "report"):
        text = (out / f"{page}.html").read_text(encoding="utf-8")
        assert "Synthetic data" in text
        assert "fictional location" in text
    index = (out / "index.html").read_text(encoding="utf-8")
    # the headline is the RPEEE statement (resource_statement.csv), not the unconstrained table
    assert "Illustrative resource statement" in index
    assert "inside an illustrative pit shell" in index
    assert "NSR" in index
    assert "JORC" in index
    assert "no Competent Person" in index
    assert "pit optimisation is deferred" not in index
    assert "SRGI2013" in index
    report = (out / "report.html").read_text(encoding="utf-8")
    # one run per page (spec 004 AC76): a site not built from the quoted run says so
    assert "configs/default.yaml" in report
    assert "numbers differ" in report
    assert "Curation query register" in report
    assert "Curation log summary" not in report
    layers = (out / "assets" / "layers.js").read_text(encoding="utf-8")
    for name in (
        "dh_collar_pt3d",
        "permit_boundary_pl",
        "geochem_soil_pt",
        "bm_cu_contour_ln",
        "land_forest_pl",
        "land_parcel_pl",
    ):
        assert f'"{name}"' in layers
    scene = json.loads((out / "assets" / "viewer3d" / "scene.json").read_text(encoding="utf-8"))
    assert {"stock", "dyke", "cu_shell", "drillholes"} <= {x["id"] for x in scene["layers"]}
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    assert total < 15_000_000


def test_clean_variant_passes_strict_validation_and_defects_fail_it(tmp_path: Path) -> None:
    cfg = str(_config(tmp_path))
    assert runner.invoke(app, ["synth", "--config", cfg, "--clean", "--no-truth"]).exit_code == 0
    assert runner.invoke(app, ["validate", "--config", cfg, "--strict"]).exit_code == 0
    assert runner.invoke(app, ["synth", "--config", cfg, "--no-truth"]).exit_code == 0
    assert runner.invoke(app, ["validate", "--config", cfg, "--strict"]).exit_code == 1
