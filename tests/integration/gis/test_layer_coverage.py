"""AC58: every layer of the project is loaded into PostGIS or skipped on purpose (no database)."""

import pyogrio

from porphyry_geomodel.infrastructure.postgis_layers import LOAD_ORDER, SKIPPED_LAYERS, plan_load
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace
from tests.integration.gis.test_constraint_parity import violations


def test_every_geopackage_layer_is_loaded_or_skipped_with_a_reason(
    gis_workspace: GisWorkspace,
) -> None:
    names = {str(n) for n, _ in pyogrio.list_layers(gis_workspace.gpkg)} - {"meta_layer"}
    known = set(LOAD_ORDER) | set(SKIPPED_LAYERS)
    assert names <= known, sorted(names - known)
    assert {
        "dh_crm_tbl",
        "dh_qc_tbl",
        "dh_query_tbl",
        "dh_extract_tbl",
        "dh_extract_table_tbl",
    } <= names


def test_the_layers_pgm_gis_loads_are_all_known_and_satisfy_the_schema(
    gis_workspace: GisWorkspace,
) -> None:
    layers = gc.collect_layers(gis_workspace.settings)
    to_load, skipped = plan_load(layers)  # raises UnknownLayerError for a layer on neither list
    loaded = {layer.name for layer in to_load}
    assert {
        "dh_collar_pt3d",
        "dh_legacycollar_pt",
        "permit_boundary_pl",
        "land_forest_pl",
    } <= loaded
    assert {"dh_crm_tbl", "dh_qc_tbl", "dh_query_tbl", "permit_overlap_tbl"} <= loaded
    # without the model step there are no block or surface products; only the flat assay export
    # is left out on purpose (the store tables and v_assay replace it in PostGIS)
    assert set(skipped) == {"dh_assay_tbl"}
    assert {"dh_sample_tbl", "dh_dispatch_tbl", "dh_result_tbl"} <= loaded
    assert violations(to_load) == []
