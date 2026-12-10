"""AC22: field mapping template with constraints, sample dataset, validating import."""

import csv
import sqlite3
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyogrio
import pytest
import yaml
from pyogrio.errors import DataLayerError, DataSourceError
from typer.testing import CliRunner

from porphyry_geomodel.domain.field_data import FIELD_LAYERS
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.cli import app
from porphyry_geomodel.interfaces.settings import Settings
from tests.conftest import CI_SMALL, small_settings

LAYERS = [spec.name for spec in FIELD_LAYERS]


@pytest.fixture(scope="module")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """Small settings with their own output folder (no project data needed)."""
    return small_settings(tmp_path_factory.mktemp("field"))


@pytest.fixture(scope="module")
def template(settings: Settings) -> Path:
    """The written template."""
    path, n_triggers = gc.build_field_template(settings)
    assert n_triggers > 20
    return path


@pytest.fixture(scope="module")
def sample(settings: Settings, template: Path) -> Path:
    """The written sample dataset."""
    path, counts = gc.write_field_sample(settings)
    assert sum(counts.values()) == 54
    return path


def test_template_has_the_three_point_layers_in_wgs84(template: Path) -> None:
    layers = {str(n): g for n, g in pyogrio.list_layers(template)}
    assert {n: layers[n] for n in LAYERS} == dict.fromkeys(LAYERS, "Point")
    for name in LAYERS:
        info = pyogrio.read_info(template, layer=name)
        assert info["crs"] == "EPSG:4326"
        assert info["features"] == 0


def test_template_value_lists_come_from_the_code_lists(template: Path) -> None:
    standards = CodeListRepository().load()
    with sqlite3.connect(template) as con:
        rows = con.execute(
            "SELECT constraint_name, value FROM gpkg_data_column_constraints "
            "WHERE constraint_type = 'enum'"
        ).fetchall()
        bound = dict(
            con.execute(
                "SELECT table_name || '.' || column_name, constraint_name FROM gpkg_data_columns "
                "WHERE constraint_name IS NOT NULL"
            ).fetchall()
        )
        ranges = con.execute(
            "SELECT min, max FROM gpkg_data_column_constraints "
            "WHERE constraint_name = 'field_soil_pt_depth_cm'"
        ).fetchall()
    lists: dict[str, set[str]] = {}
    for name, value in rows:
        lists.setdefault(name, set()).add(value)
    assert lists["field_outcrop_pt_lith_code"] == set(standards.codes("lithology"))
    assert lists["field_outcrop_pt_weathering"] == set(standards.codes("weathering"))
    assert lists["field_soil_pt_sample_type"] == {"SOIL"}
    assert lists["field_rockchip_pt_sample_type"] == {"ROCK_CHIP"}
    assert bound["field_soil_pt.sample_type"] == "field_soil_pt_sample_type"
    assert ranges == [(0, 200)]


def test_template_passes_the_standards_check(template: Path) -> None:
    report = gc.build_standards_check().execute(template)
    assert report.passed, report.violations


def _soil_row(**changes: object) -> gpd.GeoDataFrame:
    attrs: dict[str, object] = {
        "sample_id": ["S-1"],
        "sample_type": ["SOIL"],
        "observed_on": ["2026-03-14"],
        "geologist": ["RJ"],
        "depth_cm": [30.0],
        "horizon": ["B"],
        "notes": [""],
    }
    attrs.update({k: [v] for k, v in changes.items()})
    return gpd.GeoDataFrame(attrs, geometry=gpd.points_from_xy([119.6], [-4.15]), crs=4326)


@pytest.mark.parametrize(
    "changes",
    [
        {"sample_type": "ROCK_CHIP"},
        {"observed_on": "14/03/2026"},
        {"depth_cm": -1.0},
        {"depth_cm": 250.0},
    ],
)
def test_the_template_database_rejects_invalid_values(
    template: Path, tmp_path: Path, changes: dict[str, object]
) -> None:
    copy = tmp_path / "copy.gpkg"
    copy.write_bytes(template.read_bytes())
    _soil_row().to_file(copy, layer="field_soil_pt", driver="GPKG", append=True)  # valid: accepted
    assert pyogrio.read_info(copy, layer="field_soil_pt")["features"] == 1
    with pytest.raises((DataLayerError, DataSourceError, RuntimeError, OSError)):
        _soil_row(**changes).to_file(copy, layer="field_soil_pt", driver="GPKG", append=True)
    assert pyogrio.read_info(copy, layer="field_soil_pt")["features"] == 1


def test_sample_dataset_mixes_valid_and_invalid_records(sample: Path) -> None:
    frame = pyogrio.read_dataframe(sample, layer="field_soil_pt")
    assert len(frame) == 25
    assert (frame["depth_cm"] < 0).any()
    assert (frame["depth_cm"] > 200).any()


def test_import_loads_valid_records_and_reports_the_invalid_ones(
    settings: Settings, sample: Path
) -> None:
    from datetime import date

    use_case = gc.build_import_field(settings)
    result = use_case.execute(sample, date(2026, 6, 1), synthetic=True, origin="sample")
    assert result.total == {"field_outcrop_pt": 16, "field_rockchip_pt": 13, "field_soil_pt": 25}
    assert result.accepted == {"field_outcrop_pt": 12, "field_rockchip_pt": 10, "field_soil_pt": 20}
    assert len(result.rejected) == 12
    reasons = " | ".join(r for rec in result.rejected for r in rec.reasons)
    for fragment in (
        "code list lithology",
        "not an ISO date",
        "already loaded or repeated",
        "above 90",
        "required field 'sample_id'",
        "code list sample_type",
        "code list alteration",
        "below 0",
        "above 200",
        "in the future",
        "no GPS fix",
        "km from the project",
    ):
        assert fragment in reasons, fragment
    report = (gc.field_dir(settings) / "field_import_report.md").read_text(encoding="utf-8")
    assert "Loaded 42 record(s), rejected 12." in report
    with (gc.field_dir(settings) / "field_rejected.csv").open(encoding="utf-8") as fh:
        assert len(list(csv.DictReader(fh))) == 12


def test_loaded_layers_are_utm_standard_compliant_and_keep_their_positions(
    settings: Settings, sample: Path
) -> None:
    gpkg = gc.gpkg_path(settings)
    assert gc.build_standards_check().execute(gpkg).passed
    soil = pyogrio.read_dataframe(gpkg, layer="field_soil_pt")
    assert soil.crs is not None
    assert soil.crs.to_epsg() == 32750
    assert len(soil) == 20
    original = pyogrio.read_dataframe(sample, layer="field_soil_pt")
    original = original[original["sample_id"].isin(soil["sample_id"])]
    back = soil.set_index("sample_id").to_crs(4326).loc[original["sample_id"]]
    lon = back.geometry.x.to_numpy()
    lat = back.geometry.y.to_numpy()
    assert np.allclose(lon, original.geometry.x.to_numpy(), atol=1e-8)
    assert np.allclose(lat, original.geometry.y.to_numpy(), atol=1e-8)
    assert bool(soil["depth_cm"].between(0, 200).all())


def test_importing_the_same_file_again_loads_nothing_new(settings: Settings, sample: Path) -> None:
    from datetime import date

    result = gc.build_import_field(settings).execute(
        sample, date(2026, 6, 1), synthetic=True, origin="sample"
    )
    assert result.n_accepted == 0
    assert len(pyogrio.read_dataframe(gc.gpkg_path(settings), layer="field_soil_pt")) == 20


def test_cli_template_then_import(tmp_path: Path) -> None:
    data = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))
    data["paths"] = {
        "raw_dir": str(tmp_path / "raw"),
        "truth_dir": str(tmp_path / "truth"),
        "processed_dir": str(tmp_path / "processed"),
        "outputs_dir": str(tmp_path / "outputs"),
    }
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(data), encoding="utf-8")
    runner = CliRunner()
    missing = runner.invoke(app, ["field", "import", "--config", str(cfg)])
    assert missing.exit_code == 2
    made = runner.invoke(app, ["field", "template", "--config", str(cfg)])
    assert made.exit_code == 0, made.output
    done = runner.invoke(app, ["field", "import", "--config", str(cfg)])
    assert done.exit_code == 0, done.output
    assert "loaded 42 of 54" in done.output
    assert "rejected 12" in done.output
