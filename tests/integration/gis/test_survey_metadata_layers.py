"""The GeoPackage carries the surveyed collar fix and the raw readings (spec 004, AC64, AC65)."""

import json

import numpy as np
import pyogrio
import pytest

from porphyry_geomodel.infrastructure.csv_repository import CuratedCsvRepository
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.interfaces import geomodel_container
from tests.integration.gis.conftest import GisWorkspace


def test_collar_layer_sits_on_the_surveyed_fix_and_carries_its_metadata(
    gis_workspace: GisWorkspace,
) -> None:
    ws = gis_workspace
    layer = pyogrio.read_dataframe(ws.gpkg, layer="dh_collar_pt3d")
    for name in (
        "survey_method",
        "easting",
        "northing",
        "ellipsoidal_height_m",
        "geoid_n_m",
        "epoch",
        "accuracy_m",
        "accuracy_v_m",
    ):
        assert name in layer.columns, name
    assert set(layer["survey_method"]) <= {"RTK_GNSS", "DGPS"}
    curated = CuratedCsvRepository(geomodel_container.curated_dir(ws.settings)).load()
    fix = {c.hole_id: (c.easting, c.northing) for c in curated.collars}
    for _, row in layer.iterrows():
        e, n = fix[row["hole_id"]]
        assert (row.geometry.x, row.geometry.y) == pytest.approx((e, n), abs=1e-6)
        assert row["easting"] == pytest.approx(e, abs=1e-3)
    # RL = h - N + 1000, except where curation replaced an outlying RL by the DTM provisionally
    # (the surveyed fix is never overwritten)
    manifest = json.loads((ws.settings.paths.raw_dir / "manifest.json").read_text("utf-8"))
    outliers = {d["hole_id"] for d in manifest["details"]["collar_elevation_outlier"]}
    derived = layer["ellipsoidal_height_m"] - layer["geoid_n_m"] + 1000.0
    off = set(layer.loc[~np.isclose(layer["rl_m"], derived, atol=0.011), "hole_id"])
    assert off == outliers


def test_survey_table_keeps_the_reading_in_its_own_north_reference(
    gis_workspace: GisWorkspace,
) -> None:
    table = pyogrio.read_dataframe(gis_workspace.gpkg, layer="dh_survey_tbl")
    for name in ("instrument", "north_ref", "azimuth_raw_deg", "survey_date", "declination_deg"):
        assert name in table.columns, name
    assert set(table["north_ref"]) <= {"MAG", "TRUE", "GRID", "MINE"}
    assert {"MAG", "TRUE"} <= set(table["north_ref"])


def test_the_new_code_lists_are_standards() -> None:
    lists = CodeListRepository().load().lists
    assert {e.code for e in lists["survey_method"]} >= {"RTK_GNSS", "DGPS"}
    assert {e.code for e in lists["north_ref"]} == {"MAG", "TRUE", "GRID", "MINE"}
    assert {e.code for e in lists["survey_instrument"]} >= {"MAG_SS", "MAG_MS", "GYRO_NS"}


def test_the_instrument_and_method_fields_are_bound_to_their_code_lists() -> None:
    fields = {(f.layer, f.field): f.code_list for f in CodeListRepository().load().fields}
    assert fields[("dh_survey_tbl", "instrument")] == "survey_instrument"
    assert fields[("dh_survey_tbl", "north_ref")] == "north_ref"
    assert fields[("dh_collar_pt3d", "survey_method")] == "survey_method"
