"""Spec 005 AC84: the model topography is the project DTM by default, the collars only by choice."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from porphyry_geomodel.interfaces import geomodel_container
from porphyry_geomodel.interfaces.geomodel_settings import ModelSettings
from tests.conftest import small_settings


def test_the_dtm_is_the_default_topography() -> None:
    m = ModelSettings()
    assert m.topography == "dtm"
    assert m.dtm_spacing_m == 10.0


def test_an_unknown_topography_source_is_refused() -> None:
    with pytest.raises(ValidationError):
        ModelSettings(topography="lidar")  # type: ignore[arg-type]


def test_the_container_gives_the_model_the_project_dtm(tmp_path: Path) -> None:
    s = small_settings(tmp_path)
    assert geomodel_container.build_geological_model(s, audit=False).topography_source.startswith(
        "project DTM"
    )
    collars = s.model_copy(
        update={
            "modelling": s.modelling.model_copy(
                update={"model": s.modelling.model.model_copy(update={"topography": "collars"})}
            )
        }
    )
    source = geomodel_container.build_geological_model(collars, audit=False).topography_source
    assert source.startswith("interpolated from the collar")
