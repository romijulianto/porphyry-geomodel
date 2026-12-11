"""The published mine grid reproduces the repository's Helmert transformation (AC90)."""

import json
from pathlib import Path

import numpy as np
import pyproj
import pytest

from porphyry_geomodel.infrastructure.interop.mine_grid_files import (
    JSON_NAME,
    PROJ_NAME,
    WKT_NAME,
    definition_reference,
    write_definition,
)
from porphyry_geomodel.interfaces.georeference import (
    build_mine_grid_definition,
    build_transform,
)
from tests.conftest import small_raw_repository, small_settings

TOLERANCE_M = 1e-3  # AC90: 1 mm


@pytest.fixture(scope="module")
def definition(tmp_path_factory: pytest.TempPathFactory):
    return build_mine_grid_definition(small_settings(tmp_path_factory.mktemp("mg")))


def _pipeline(definition) -> pyproj.Transformer:
    return pyproj.Transformer.from_pipeline(definition.proj_pipeline())


def test_pipeline_reproduces_the_helmert_at_the_control_points(definition) -> None:
    pipe = _pipeline(definition)
    for p in definition.control_points:
        x, y, _ = pipe.transform(p.utm_e, p.utm_n, 0.0)
        ref_x, ref_y = definition.transform.from_utm(p.utm_e, p.utm_n)
        assert abs(x - float(ref_x)) < TOLERANCE_M
        assert abs(y - float(ref_y)) < TOLERANCE_M


def test_pipeline_reproduces_the_helmert_at_the_collars(clean_dir: Path, tmp_path: Path) -> None:
    settings = small_settings(tmp_path)
    definition = build_mine_grid_definition(settings)
    transform = build_transform(settings)
    collars = small_raw_repository(clean_dir).load().collars
    assert len(collars) > 10
    pipe = _pipeline(definition)
    worst = 0.0
    for c in collars:
        e, n = transform.to_utm(c.x, c.y)
        x, y, rl = pipe.transform(float(e), float(n), c.z - 1000.0)
        worst = max(worst, abs(x - c.x), abs(y - c.y), abs(rl - c.z))
    assert worst < TOLERANCE_M


def test_pipeline_is_invertible_to_the_micrometre(definition) -> None:
    pipe = _pipeline(definition)
    e, n, h = 270049.248, 9780008.572, 123.456
    back = pipe.transform(*pipe.transform(e, n, h), direction="INVERSE")
    assert np.allclose(back, (e, n, h), atol=1e-6)


def test_wkt2_loads_as_an_engineering_crs(definition) -> None:
    crs = pyproj.CRS.from_wkt(definition.wkt2())
    assert crs.type_name == "Engineering CRS"
    assert len(crs.axis_info) == 3
    assert [a.direction for a in crs.axis_info] == ["east", "north", "up"]


def test_files_are_written_and_the_reference_matches(definition, tmp_path: Path) -> None:
    paths = write_definition(definition, tmp_path / "mg")
    assert {p.name for p in paths} == {JSON_NAME, WKT_NAME, PROJ_NAME}
    data = json.loads((tmp_path / "mg" / JSON_NAME).read_text(encoding="utf-8"))
    assert data["proj_pipeline_utm_to_mine"] == (tmp_path / "mg" / PROJ_NAME).read_text().strip()
    assert data["wkt2"] == (tmp_path / "mg" / WKT_NAME).read_text().strip()
    ref = definition_reference(definition, "../mine_grid/" + JSON_NAME)
    import hashlib

    assert ref["sha256"] == hashlib.sha256((tmp_path / "mg" / JSON_NAME).read_bytes()).hexdigest()
    again = write_definition(definition, tmp_path / "mg2")
    assert (tmp_path / "mg2" / JSON_NAME).read_bytes() == (tmp_path / "mg" / JSON_NAME).read_bytes()
    assert len(again) == 3
