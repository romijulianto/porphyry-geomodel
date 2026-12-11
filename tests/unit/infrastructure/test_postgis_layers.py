"""AC58: every layer is loaded or skipped on purpose; an unknown layer stops the load."""

import re

import pytest

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.infrastructure.postgis_layers import (
    LOAD_ORDER,
    SCHEMA_FILE,
    SKIPPED_LAYERS,
    UnknownLayerError,
    plan_load,
)


def _layer(name: str) -> LayerData:
    return LayerData(name=name, geometry_type="", epsg=None, columns={"a": [1]})


def test_an_unknown_layer_raises_and_names_the_layer() -> None:
    with pytest.raises(UnknownLayerError, match="mystery_layer_pt"):
        plan_load([_layer("dh_sample_tbl"), _layer("mystery_layer_pt")])


def test_skipped_layers_are_reported_not_loaded_and_not_an_error() -> None:
    skipped_name = next(iter(SKIPPED_LAYERS))
    load, skipped = plan_load([_layer("dh_collar_pt3d"), _layer(skipped_name)])
    assert [layer.name for layer in load] == ["dh_collar_pt3d"]
    assert skipped == {skipped_name: SKIPPED_LAYERS[skipped_name]}


def test_layers_load_parents_first_whatever_the_input_order() -> None:
    names = [
        "dh_result_tbl",
        "dh_dispatch_tbl",
        "dh_sample_tbl",
        "dh_collar_pt3d",
        "dh_crm_tbl",
        "dh_qc_tbl",
    ]
    load, _ = plan_load([_layer(n) for n in names])
    ordered = [layer.name for layer in load]
    assert ordered == sorted(ordered, key=LOAD_ORDER.index)
    assert ordered.index("dh_collar_pt3d") < ordered.index("dh_sample_tbl")
    assert ordered.index("dh_sample_tbl") < ordered.index("dh_dispatch_tbl")
    assert ordered.index("dh_dispatch_tbl") < ordered.index("dh_result_tbl")
    assert ordered.index("dh_crm_tbl") < ordered.index("dh_qc_tbl")


def test_skip_list_and_load_order_are_disjoint_and_every_skip_has_a_reason() -> None:
    assert not set(LOAD_ORDER) & set(SKIPPED_LAYERS)
    assert all(len(reason) > 20 for reason in SKIPPED_LAYERS.values())


def test_every_loaded_layer_has_a_table_in_the_schema() -> None:
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql))
    assert set(LOAD_ORDER) <= tables


def test_the_flat_assay_export_is_skipped_in_postgis_with_its_reason() -> None:
    """ADR-0031: PostGIS holds sample, dispatch and result; v_assay replaces the flat table."""
    assert "dh_assay_tbl" in SKIPPED_LAYERS
    assert "dh_assay_tbl" not in LOAD_ORDER
    assert "v_assay" in SKIPPED_LAYERS["dh_assay_tbl"]
