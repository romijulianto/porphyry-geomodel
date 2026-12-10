"""End-to-end: the pgm CLI runs synth, validate, qaqc and composite on the small config."""

from pathlib import Path

import yaml
from typer.testing import CliRunner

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
    for name in ("collar", "survey", "assay", "lithology", "qc", "crm"):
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
    assert "estimate: done" in result.output
    # block model, contours, sections and the imported stock surface reach the GeoPackage
    import pyogrio

    gpkg = tmp_path / "outputs" / "gis" / "porphyry_geomodel.gpkg"
    layers = {str(n) for n, _ in pyogrio.list_layers(gpkg)}
    assert {"bm_block_pt3d", "geol_section_ln", "geol_stock_footprint_pl"} <= layers
    assert "geol_stock_contour_ln" in layers
    blocks = pyogrio.read_dataframe(gpkg, layer="bm_block_pt3d")
    assert len(blocks) > 0
    assert (blocks["cu_ok_pct"] >= 0.1).all()
    assert (blocks.geometry.has_z).all()
    assert "0 violations" in result.output


def test_clean_variant_passes_strict_validation_and_defects_fail_it(tmp_path: Path) -> None:
    cfg = str(_config(tmp_path))
    assert runner.invoke(app, ["synth", "--config", cfg, "--clean", "--no-truth"]).exit_code == 0
    assert runner.invoke(app, ["validate", "--config", cfg, "--strict"]).exit_code == 0
    assert runner.invoke(app, ["synth", "--config", cfg, "--no-truth"]).exit_code == 0
    assert runner.invoke(app, ["validate", "--config", cfg, "--strict"]).exit_code == 1
