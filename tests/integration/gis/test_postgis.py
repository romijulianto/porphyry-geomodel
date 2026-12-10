"""AC16: PostGIS enforces interval integrity. Skipped (not failed) without PGM_POSTGIS_URL."""

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.infrastructure.postgis import PostgisLoader, UnknownLayerError


def _count(loader: PostgisLoader, table: str) -> int:
    from sqlalchemy import text

    with loader.engine.connect() as con:
        return int(con.execute(text(f"SELECT count(*) FROM geodb.{table}")).scalar_one())


def test_every_layer_is_loaded_with_its_feature_count(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    """AC58: project, QC, register, permit, overlay and stock layers all land in their tables."""
    for layer in full_layers:
        assert _count(postgis_loaded, layer.name) == layer.n_features, layer.name


def test_skipped_layers_are_reported_and_an_unknown_layer_raises(
    postgis_loaded: PostgisLoader,
) -> None:
    flat = LayerData(name="bm_block_pt3d", geometry_type="", epsg=None, columns={"a": [1]})
    assert postgis_loaded.load([flat]) == {}
    assert "bm_block_pt3d" in postgis_loaded.skipped
    mystery = LayerData(name="mystery_layer_tbl", geometry_type="", epsg=None, columns={"a": [1]})
    with pytest.raises(UnknownLayerError, match="mystery_layer_tbl"):
        postgis_loaded.load([mystery])


def test_overlapping_assay_interval_is_rejected(postgis_loaded: PostgisLoader) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with postgis_loaded.engine.connect() as con:
        hole, lo, hi = con.execute(
            text(
                "SELECT hole_id, from_m, to_m FROM geodb.dh_assay_tbl ORDER BY hole_id, from_m LIMIT 1"
            )
        ).one()
    insert = text(
        "INSERT INTO geodb.dh_assay_tbl "
        "(sample_id, hole_id, from_m, to_m, cu_flag, au_flag, sample_status, qc_status, "
        "cu_dl_pct, au_dl_ppm, cu_unit, au_unit) "
        "VALUES (:s, :h, :f, :t, 'ok', 'ok', 'ASSAYED', 'accepted', 0.001, 0.005, 'pct', 'ppm')"
    )
    with (
        pytest.raises(IntegrityError, match="ex_assay_no_overlap"),
        postgis_loaded.engine.begin() as con,
    ):
        con.execute(
            insert, {"s": "X-OVERLAP", "h": hole, "f": float(lo) + 0.5, "t": float(hi) + 0.5}
        )
    with (
        pytest.raises(IntegrityError, match="ck_assay_interval"),
        postgis_loaded.engine.begin() as con,
    ):
        con.execute(insert, {"s": "X-REVERSED", "h": hole, "f": 900.0, "t": 899.0})
    with pytest.raises(IntegrityError, match="foreign key"), postgis_loaded.engine.begin() as con:
        con.execute(insert, {"s": "X-ORPHAN", "h": "NO-SUCH-HOLE", "f": 1.0, "t": 2.0})


def test_unknown_lithology_code_is_rejected(postgis_loaded: PostgisLoader) -> None:
    from sqlalchemy.exc import IntegrityError

    bad = LayerData(
        name="dh_lithology_tbl",
        geometry_type="",
        epsg=None,
        columns={
            "hole_id": ["BH001"],
            "from_m": [9000.0],
            "to_m": [9001.0],
            "lith_code": ["XXX"],
            "weathering": ["HYP"],
        },
    )
    with pytest.raises(IntegrityError, match="foreign key"):
        postgis_loaded.load([bad])


def test_geometry_srid_is_enforced(postgis_loaded: PostgisLoader) -> None:
    from sqlalchemy.exc import DBAPIError

    layer = LayerData(
        name="geophys_mag_pt",
        geometry_type="Point",
        epsg=4326,
        columns={
            "line_id": ["L0"],
            "station_id": ["S-BAD"],
            "x_mine": [0.0],
            "y_mine": [0.0],
            "tmi_nt": [1.0],
        },
        geometries=[wkt_point(119.0, -4.0)],
    )
    with pytest.raises(DBAPIError):
        postgis_loaded.load([layer])


def test_new_constraints_reject_bad_rows(postgis_loaded: PostgisLoader) -> None:
    """AC60: flag and unit lists, positive detection limits and non-overlapping density."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with postgis_loaded.engine.connect() as con:
        hole, lo, hi = con.execute(
            text("SELECT hole_id, from_m, to_m FROM geodb.dh_density_tbl LIMIT 1")
        ).one()
    insert = text(
        "INSERT INTO geodb.dh_density_tbl (hole_id, from_m, to_m, density_t_m3, method) "
        "VALUES (:h, :f, :t, 2.7, :m)"
    )
    with (
        pytest.raises(IntegrityError, match="ex_density_no_overlap"),
        postgis_loaded.engine.begin() as con,
    ):
        # a different start than the primary key row, so the exclusion constraint is the one that fires
        con.execute(insert, {"h": hole, "f": float(lo) + 0.01, "t": float(hi) + 0.5, "m": "ARCH"})
    with pytest.raises(IntegrityError, match="method"), postgis_loaded.engine.begin() as con:
        con.execute(insert, {"h": hole, "f": 900.0, "t": 900.5, "m": "GUESS"})
    bad_flag = text(
        "UPDATE geodb.dh_assay_tbl SET cu_flag = 'maybe' WHERE sample_id = "
        "(SELECT sample_id FROM geodb.dh_assay_tbl LIMIT 1)"
    )
    with pytest.raises(IntegrityError, match="cu_flag"), postgis_loaded.engine.begin() as con:
        con.execute(bad_flag)
    bad_dl = text(
        "UPDATE geodb.dh_assay_tbl SET cu_dl_pct = 0 WHERE sample_id = "
        "(SELECT sample_id FROM geodb.dh_assay_tbl LIMIT 1)"
    )
    with pytest.raises(IntegrityError, match="cu_dl_pct"), postgis_loaded.engine.begin() as con:
        con.execute(bad_dl)


def test_collar_geometry_is_point_z(postgis_loaded: PostgisLoader) -> None:
    """AC60: the collar column is PointZ, so a flat point is refused by the type modifier."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with postgis_loaded.engine.connect() as con:
        kind, srid = con.execute(
            text(
                "SELECT type, srid FROM geometry_columns "
                "WHERE f_table_schema = 'geodb' AND f_table_name = 'dh_collar_pt3d'"
            )
        ).one()
    assert (kind, srid) == ("POINT", 9490)
    with postgis_loaded.engine.connect() as con:
        coord_dimension = con.execute(
            text(
                "SELECT coord_dimension FROM geometry_columns "
                "WHERE f_table_schema = 'geodb' AND f_table_name = 'dh_collar_pt3d'"
            )
        ).scalar_one()
    assert coord_dimension == 3
    flat = LayerData(
        name="dh_collar_pt3d",
        geometry_type="Point",
        epsg=9490,
        columns={
            "hole_id": ["X-FLAT"],
            "hole_type": ["DD"],
            "x_mine": [0.0],
            "y_mine": [0.0],
            "rl_m": [0.0],
            "elevation_m": [0.0],
            "max_depth_m": [10.0],
            "precollar_m": [0.0],
            "survey_confidence": ["HIGH"],
        },
        geometries=[wkt_point(790000.0, 9540000.0)],
    )
    with pytest.raises(DBAPIError):
        postgis_loaded.load([flat])
