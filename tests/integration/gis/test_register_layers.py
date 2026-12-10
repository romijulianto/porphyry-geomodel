"""AC58: the query register, the extract versions and the QC tables become layers."""

import json

from porphyry_geomodel.infrastructure.curation_register import CsvCurationRegister
from porphyry_geomodel.interfaces import geomodel_container
from tests.integration.gis.conftest import GisWorkspace


def test_register_reads_the_queries_and_the_extract_manifest(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    register = CsvCurationRegister(
        geomodel_container.curated_dir(s), s.paths.outputs_dir / "curation"
    )
    manifest = json.loads(
        (geomodel_container.curated_dir(s) / "extract_manifest.json").read_text(encoding="utf-8")
    )
    (extract,) = register.extracts()
    assert extract.name == manifest["extract"]
    assert extract.sha256 == manifest["sha256"]
    assert dict(extract.tables) == manifest["tables"]
    assert extract.n_assays == manifest["n_assays"]
    queries = register.queries()
    n_by_status = {"open": 0, "closed": 0}
    for q in queries:
        n_by_status[q.status.value] += 1
    assert n_by_status == manifest["queries_by_status"] | {
        k: 0 for k in n_by_status if k not in manifest["queries_by_status"]
    }
    assert all(q.query_id and q.rule and q.owner for q in queries)


def test_the_published_layers_include_qc_and_register_tables(gis_workspace: GisWorkspace) -> None:
    counts = gis_workspace.result.counts
    assert counts["dh_crm_tbl"] >= 1
    assert counts["dh_qc_tbl"] >= 1
    assert counts["dh_query_tbl"] >= 1
    assert counts["dh_extract_tbl"] == 1
    assert counts["dh_extract_table_tbl"] >= 10  # one row per table file of the extract


def test_the_query_register_carries_the_disturbed_magnetic_station_queries(
    gis_workspace: GisWorkspace,
) -> None:
    """Spec 004: the curation query raised for a magnetite-disturbed station (AC64) reaches the
    query register layer (AC58) with its owner, and every owner the curation step can assign is
    one the PostGIS CHECK of ``dh_query_tbl.owner`` accepts."""
    import re

    import pyogrio

    from porphyry_geomodel.domain.curation import REGISTER_RULES
    from porphyry_geomodel.infrastructure.postgis_layers import SQL_DIR

    table = pyogrio.read_dataframe(gis_workspace.gpkg, layer="dh_query_tbl")
    magnetic = table[table["rule_name"] == "interpolate_disturbed_magnetic_azimuth"]
    assert len(magnetic) >= 1
    assert set(magnetic["owner"]) == {"survey"}
    assert set(magnetic["table_name"]) == {"survey"}
    assert all("@" in str(k) for k in magnetic["record_key"])  # hole@depth of the station
    ddl = (SQL_DIR / "schema.sql").read_text(encoding="utf-8")
    owners = re.search(r"owner\s+text NOT NULL CHECK \(owner IN \(([^)]*)\)\)", ddl)
    assert owners is not None
    allowed = {o.strip().strip("'") for o in owners.group(1).split(",")}
    assert {owner for owner, _, _ in REGISTER_RULES.values()} <= allowed
