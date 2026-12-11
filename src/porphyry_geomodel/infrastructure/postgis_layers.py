"""Which GeoPackage layers go to PostGIS, in which order, and which are left out on purpose.

No database code here: the rules can be tested without PostGIS. ``PostgisLoader`` applies them.
Every layer of the project GeoPackage is in exactly one of two places: ``LOAD_ORDER`` (it has a
table in ``sql/postgis/schema.sql``) or ``SKIPPED_LAYERS`` (with the reason). A layer in neither
raises ``UnknownLayerError``, so a new layer cannot be forgotten silently.
"""

from collections.abc import Sequence
from pathlib import Path

from porphyry_geomodel.application.gis_model import LayerData

SQL_DIR = Path(__file__).resolve().parents[3] / "sql" / "postgis"
SCHEMA_FILE = SQL_DIR / "schema.sql"
# Applied after the schema, in this order: audit trigger and columns, functions, views, roles.
EXTENSION_FILES = ("audit.sql", "functions.sql", "views.sql", "roles.sql")

# Parents first: foreign keys need the collar, the code lists and the parent tables to exist.
LOAD_ORDER = (
    "dh_collar_pt3d",
    "dh_trace_ln3d",
    "dh_survey_tbl",
    "dh_lithology_tbl",
    "dh_sample_tbl",
    "dh_dispatch_tbl",
    "dh_result_tbl",
    "dh_alteration_tbl",
    "dh_recovery_tbl",
    "dh_density_tbl",
    "dh_seqcu_tbl",
    "dh_multielement_tbl",
    "dh_composite_pt3d",
    "dh_legacycollar_pt",
    "dh_crm_tbl",
    "dh_qc_tbl",
    "dh_query_tbl",
    "dh_extract_tbl",
    "dh_extract_table_tbl",
    "geochem_soil_pt",
    "geochem_rockchip_pt",
    "geophys_mag_pt",
    "permit_boundary_pl",
    "permit_vertex_pt",
    "land_forest_pl",
    "land_spatialplan_pl",
    "land_neighbourpermit_pl",
    "land_parcel_pl",
    "permit_overlap_tbl",
    "geol_stock_tin_pl3d",
    "bm_pit_shell_pl",
)

# code table -> code list of the packaged standards (src/porphyry_geomodel/standards/*.csv)
CODE_TABLES = {
    "std_lithology": "lithology",
    "std_weathering": "weathering",
    "std_alteration": "alteration",
    "std_sample_type": "sample_type",
    "std_hole_type": "hole_type",
    "std_qc_type": "qc_type",
    "std_confidence": "confidence",
    "std_forest_function": "forest_function",
    "std_ppkh_status": "ppkh_status",
    "std_plan_zone": "plan_zone",
    "std_parcel_holder": "parcel_holder",
    "std_survey_method": "survey_method",
    "std_north_ref": "north_ref",
    "std_survey_instrument": "survey_instrument",
    "std_result_type": "result_type",
}
# GeoPackage layers that are deliberately not loaded, with the reason.
SKIPPED_LAYERS: dict[str, str] = {
    "dh_assay_tbl": (
        "flat best-value export of the assay store for GIS clients; PostGIS holds the normalised "
        "dh_sample_tbl, dh_dispatch_tbl and dh_result_tbl and derives the same rows in the view "
        "v_assay (ADR-0033)"
    ),
    "bm_block_pt3d": (
        "derived estimation output (thinned block centroids): regenerable from the model step "
        "and bulky; the table of record is the block model CSV"
    ),
    "bm_cu_contour_ln": "derived cartographic product of the block model; regenerable",
    "bm_pit_floor_pl3d": (
        "stepped 3D floor of the pit shells, a drawing aid regenerable from pgm report; the "
        "footprint bm_pit_shell_pl is the table PostGIS measures"
    ),
    "geol_section_ln": "plan trace of a section: a drawing aid of the map sheet, no database role",
    "geol_stock_footprint_pl": (
        "2D shadow of the stock surface; the 3D triangles are loaded as geol_stock_tin_pl3d"
    ),
    "geol_stock_contour_ln": "derived elevation contours of the stock surface; regenerable",
    "target_drill_pl": (
        "derived targeting output, not an observation; the targeting step owns its lifecycle"
    ),
    "ref_porphyry_deposit_pt": (
        "external regional reference layer in EPSG:4326, not project data; kept out of the "
        "project SRID 9490 schema"
    ),
    "field_outcrop_pt": "field capture layer: ingested from the field GeoPackage, not curated yet",
    "field_rockchip_pt": "field capture layer: ingested from the field GeoPackage, not curated yet",
    "field_soil_pt": "field capture layer: ingested from the field GeoPackage, not curated yet",
    "meta_layer": (
        "GeoPackage-side catalogue of layer titles and vertical datums; PostGIS keeps this "
        "information in the table and column comments"
    ),
}


class UnknownLayerError(ValueError):
    """A layer that is neither loaded nor on the skip list."""


def plan_load(layers: Sequence[LayerData]) -> tuple[list[LayerData], dict[str, str]]:
    """Split ``layers`` into those to load (parents first) and the skipped ones with the reason.

    Raises ``UnknownLayerError`` before anything is loaded if a layer is on neither list.
    """
    unknown = sorted(
        layer.name
        for layer in layers
        if layer.name not in LOAD_ORDER and layer.name not in SKIPPED_LAYERS
    )
    if unknown:
        raise UnknownLayerError(
            f"layer(s) {unknown} are neither in LOAD_ORDER nor in SKIPPED_LAYERS "
            "(infrastructure/postgis_layers.py): add a table to schema.sql or a skip reason"
        )
    by_name = {layer.name: layer for layer in layers}
    load = [by_name[name] for name in LOAD_ORDER if name in by_name]
    skipped = {name: SKIPPED_LAYERS[name] for name in by_name if name in SKIPPED_LAYERS}
    return load, skipped
