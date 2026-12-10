"""AC17: the produced GeoPackage passes; a deliberately broken copy reports each violation type."""

import shutil
import sqlite3
from pathlib import Path

import pyogrio
import pytest
from typer.testing import CliRunner

from porphyry_geomodel.domain.standards import StandardRule
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.cli import app
from tests.integration.gis.conftest import GisWorkspace


def test_produced_geopackage_passes(gis_workspace: GisWorkspace) -> None:
    report = gc.build_standards_check().execute(gis_workspace.gpkg)
    assert report.passed, report.to_markdown()
    assert report.n_layers >= 10


@pytest.fixture(scope="module")
def broken(gis_workspace: GisWorkspace, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy with one deliberate defect per rule."""
    path = tmp_path_factory.mktemp("broken") / "broken.gpkg"
    shutil.copy(gis_workspace.gpkg, path)
    soil = pyogrio.read_dataframe(path, layer="geochem_soil_pt")
    soil.head(3).to_file(path, layer="SoilSamples", driver="GPKG")  # STD-NAME
    soil.head(3).to_file(path, layer="foo_soil_pt", driver="GPKG")  # STD-THEME
    soil.head(3).to_file(path, layer="geochem_lines_ln", driver="GPKG")  # STD-GEOM (points as ln)
    soil.drop(columns=["cu_ppm"]).head(3).to_file(path, layer="geochem_nocu_pt", driver="GPKG")
    soil.drop(columns=["cu_ppm"]).to_file(path, layer="geochem_soil_pt", driver="GPKG")  # STD-FIELD
    soil.rename(columns={"mo_ppm": "MoPPM"}).head(3).to_file(
        path, layer="geochem_case_pt", driver="GPKG"
    )  # FIELDNAME
    soil.head(3).to_crs(4326).to_file(
        path, layer="dh_wrongcrs_pt", driver="GPKG"
    )  # STD-CRS-ALLOWED
    soil.head(3).set_crs(None, allow_override=True).to_file(
        path, layer="dh_nocrs_pt", driver="GPKG"
    )  # DECLARED
    with sqlite3.connect(path) as con:
        con.execute("UPDATE dh_lithology_tbl SET lith_code = 'XXX' WHERE rowid = 1")  # STD-CODE
        con.execute(
            "UPDATE dh_assay_tbl SET sample_id = (SELECT sample_id FROM dh_assay_tbl WHERE rowid = 1)"
            " WHERE rowid = 2"
        )  # STD-PK
        con.execute(
            "UPDATE meta_layer SET vertical_datum = '' WHERE layer_name = 'dh_composite_pt3d'"
        )  # STD-VDATUM
        con.execute("DELETE FROM meta_layer WHERE layer_name = 'dh_collar_pt3d'")  # STD-META
        con.execute(
            "UPDATE meta_layer SET license = '' WHERE layer_name = 'dh_trace_ln3d'"
        )  # STD-META
    return path


@pytest.mark.parametrize(
    ("rule", "layer"),
    [
        (StandardRule.NAME_PATTERN, "SoilSamples"),
        (StandardRule.THEME, "foo_soil_pt"),
        (StandardRule.GEOMETRY, "geochem_lines_ln"),
        (StandardRule.REQUIRED_FIELD, "geochem_soil_pt"),
        (StandardRule.FIELD_NAME, "geochem_case_pt"),
        (StandardRule.CODE_VALUE, "dh_lithology_tbl"),
        (StandardRule.PRIMARY_KEY, "dh_assay_tbl"),
        (StandardRule.CRS_ALLOWED, "dh_wrongcrs_pt"),
        (StandardRule.CRS_DECLARED, "dh_nocrs_pt"),
        (StandardRule.METADATA, "dh_collar_pt3d"),
        (StandardRule.METADATA, "dh_trace_ln3d"),
        (StandardRule.VERTICAL_DATUM, "dh_composite_pt3d"),
    ],
)
def test_each_rule_reports_its_violation(broken: Path, rule: StandardRule, layer: str) -> None:
    report = gc.build_standards_check().execute(broken)
    assert (rule, layer) in {(v.rule, v.layer) for v in report.violations}


def test_cli_exit_codes_and_report(
    gis_workspace: GisWorkspace, broken: Path, tmp_path: Path
) -> None:
    runner = CliRunner()
    cfg = tmp_path / "c.yaml"
    cfg.write_text("{}", encoding="utf-8")
    ok = runner.invoke(app, ["standards", "check", str(gis_workspace.gpkg), "--config", str(cfg)])
    assert ok.exit_code == 0, ok.output
    bad = runner.invoke(app, ["standards", "check", str(broken), "--config", str(cfg)])
    assert bad.exit_code == 1
    assert "STD-NAME" in bad.output
    assert (broken.parent / "standards_report.md").exists()
    missing = runner.invoke(
        app, ["standards", "check", str(tmp_path / "none.gpkg"), "--config", str(cfg)]
    )
    assert missing.exit_code == 2
