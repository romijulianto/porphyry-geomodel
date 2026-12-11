"""AC57 / AC59 / AC60 live: the spatial SQL agrees with the Python pipeline; roles and audit work.

Every test compares a result computed in PostGIS (views and functions in ``sql/postgis``) with the
result the pipeline computed for the same data, within a stated tolerance:

* overlap hectares (permit and pit shells): 0.01 ha. The pipeline rounds to 0.001 ha; both measure geodesic areas of a
  planar UTM intersection on the WGS 84 ellipsoid, so the remainder is rounding. The smallest
  class is about 10 ha, so 0.01 ha is 0.1 percent of it and 0.002 percent of the 484 ha permit.
* collars outside the permit: exact (a set of hole ids).
* composite distances to the stock TIN: 1e-3 m (the WKT coordinates carry 4 decimals; the numpy
  oracle in ``oracles.py`` is exact).
* QC failures: exact (counts of CRM results and the set of failed batches).
* EPSG:9490 to WGS 84: 0.5 m, see ``test_epsg_9490_transforms_like_pyproj``.

Skipped (not failed) without PGM_POSTGIS_URL: the live job in CI sets it.
"""

import math
from collections import Counter

import numpy as np
import pytest
import shapely

pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.pit_constraints import CONSTRAINED, UNCONSTRAINED
from porphyry_geomodel.application.pit_layers import OVERLAP_FIELDS
from porphyry_geomodel.domain.qaqc import QcStatus
from porphyry_geomodel.domain.qaqc_actions import assess_batches
from porphyry_geomodel.domain.qc_records import QcType
from porphyry_geomodel.infrastructure.postgis import PostgisLoader
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace
from tests.integration.gis.oracles import distance_to_surface

OVERLAP_TOLERANCE_HA = 0.01
DISTANCE_TOLERANCE_M = 1e-3


def _layer(layers: list[LayerData], name: str) -> LayerData:
    return next(layer for layer in layers if layer.name == name)


def _query(loader: PostgisLoader, sql: str, **params: object) -> list[tuple[object, ...]]:
    with loader.engine.connect() as con:
        return [tuple(r) for r in con.execute(text(sql), params)]


# --- permit overlap ---------------------------------------------------------------------------


def test_overlap_per_zone_matches_the_pipeline(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    expected: dict[tuple[str, str], float] = {}
    for table, category in (
        ("land_forest_pl", "forest_area"),
        ("land_spatialplan_pl", "spatial_plan"),
        ("land_neighbourpermit_pl", "neighbour_permit"),
        ("land_parcel_pl", "land_parcel"),
    ):
        layer = _layer(full_layers, table)
        for zone_id, ha in zip(
            layer.columns["zone_id"], layer.columns["overlap_ha_permit"], strict=True
        ):
            expected[(category, str(zone_id))] = float(ha)  # type: ignore[arg-type]
    rows = _query(
        postgis_loaded, "SELECT category, zone_id, overlap_ha FROM geodb.v_permit_overlap_zone"
    )
    got = {(str(c), str(z)): float(ha) for c, z, ha in rows}  # type: ignore[arg-type]
    assert got.keys() == expected.keys()
    for key, ha in expected.items():
        assert got[key] == pytest.approx(ha, abs=OVERLAP_TOLERANCE_HA), key
    assert max(expected.values()) > 10.0  # the comparison is not between zeros


def test_overlap_per_class_matches_the_pipeline_table(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    table = _layer(full_layers, "permit_overlap_tbl")
    expected = {
        (str(c), str(k), str(s)): float(ha)  # type: ignore[arg-type]
        for c, k, s, ha in zip(
            table.columns["category"],
            table.columns["class_code"],
            table.columns["status"],
            table.columns["overlap_ha"],
            strict=True,
        )
    }
    rows = _query(
        postgis_loaded,
        "SELECT category, class_code, status, overlap_ha FROM geodb.v_permit_overlap_class",
    )
    got = {(str(c), str(k), str(s)): float(ha) for c, k, s, ha in rows}  # type: ignore[arg-type]
    assert got.keys() == expected.keys()
    for key, ha in expected.items():
        assert got[key] == pytest.approx(ha, abs=OVERLAP_TOLERANCE_HA), key


def test_pit_shell_overlap_with_each_constraint_matches_the_pipeline(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    """Spec 005 AC86: ``pit_shell_overlap`` and its view against the pipeline's hectares."""
    layer = _layer(full_layers, "bm_pit_shell_pl")
    expected: dict[tuple[str, str], float] = {}
    for i, shell_id in enumerate(layer.columns["shell_id"]):
        for name, key in OVERLAP_FIELDS.items():
            expected[(str(shell_id), key)] = float(layer.columns[name][i])  # type: ignore[arg-type]
    rows = _query(
        postgis_loaded, "SELECT shell_id, constraint_key, overlap_ha FROM geodb.v_pit_shell_overlap"
    )
    got = {(str(s), str(k)): float(ha) for s, k, ha in rows}  # type: ignore[arg-type]
    assert got.keys() == expected.keys()
    for key, ha in expected.items():
        assert got[key] == pytest.approx(ha, abs=OVERLAP_TOLERANCE_HA), key
    keys = OVERLAP_FIELDS.values()
    assert min(expected[(UNCONSTRAINED, k)] for k in keys) > 1.0  # every layer is crossed
    assert max(expected[(CONSTRAINED, k)] for k in keys) < OVERLAP_TOLERANCE_HA  # and cleared
    one = _query(postgis_loaded, "SELECT * FROM geodb.pit_shell_overlap('CONSTRAINED')")
    assert {(str(r[0]), str(r[1])) for r in one} == {k for k in expected if k[0] == CONSTRAINED}
    areas = _query(
        postgis_loaded,
        "SELECT shell_id, area_ha, ST_Area(ST_Transform(geom, 4326)::geography) / 1e4 "
        "FROM geodb.bm_pit_shell_pl",
    )
    assert len(areas) == 2
    for shell_id, stored, measured in areas:
        assert float(measured) == pytest.approx(float(stored), abs=OVERLAP_TOLERANCE_HA), shell_id  # type: ignore[arg-type]


def test_overlap_agrees_with_the_permit_geodesic_area(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    """The forest classes (with the remainder) and the plan classes each cover the whole permit."""
    permit_ha = float(_layer(full_layers, "permit_boundary_pl").columns["area_ha_geodesic"][0])  # type: ignore[arg-type]
    totals = dict(
        _query(
            postgis_loaded,
            "SELECT category, sum(overlap_ha) FROM geodb.v_permit_overlap_class "
            "WHERE category IN ('forest_area', 'spatial_plan') GROUP BY category",
        )
    )
    for category, total in totals.items():
        assert float(total) == pytest.approx(permit_ha, abs=OVERLAP_TOLERANCE_HA), category  # type: ignore[arg-type]


# --- collars outside the permit ------------------------------------------------------------------


def _outside_permit(
    full_layers: list[LayerData], extra: dict[str, tuple[float, float]]
) -> set[str]:
    """The pipeline's test (shapely ``covers``, as ShapelyPermitContainment) on the same layers."""
    permit = shapely.from_wkt(_layer(full_layers, "permit_boundary_pl").geometries[0])  # type: ignore[index]
    collars = _layer(full_layers, "dh_collar_pt3d")
    points = {
        str(h): shapely.from_wkt(w)
        for h, w in zip(collars.columns["hole_id"], collars.geometries, strict=True)  # type: ignore[arg-type]
    }
    points |= {h: shapely.Point(e, n) for h, (e, n) in extra.items()}
    return {h for h, p in points.items() if not shapely.covers(permit, p)}


def test_collars_outside_the_permit_match_shapely(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    assert {
        r[0] for r in _query(postgis_loaded, "SELECT hole_id FROM geodb.v_collar_outside_permit")
    } == (_outside_permit(full_layers, {}))
    # the synthetic collars are all inside; add two outside collars and one on the boundary in a
    # transaction that is rolled back, so that the comparison is not between two empty sets
    permit = shapely.from_wkt(_layer(full_layers, "permit_boundary_pl").geometries[0])  # type: ignore[index]
    minx, miny, maxx, _maxy = permit.bounds
    cx = 0.5 * (minx + maxx)
    extra = {
        "X-OUT-EAST": (maxx + 500.0, miny + 100.0),
        "X-OUT-SOUTH": (cx, miny - 20.0),
    }
    insert = text(
        "INSERT INTO geodb.dh_collar_pt3d (hole_id, hole_type, x_mine, y_mine, rl_m, elevation_m, "
        "max_depth_m, precollar_m, survey_confidence, geom) "
        "VALUES (:h, 'DD', 0, 0, 1000, 0, 10, 0, 'HIGH', ST_SetSRID(ST_MakePoint(:e, :n, 0), 9490))"
    )
    with postgis_loaded.engine.connect() as con:
        trans = con.begin()
        for hole, (e, n) in extra.items():
            con.execute(insert, {"h": hole, "e": e, "n": n})
        sql_outside = {
            r[0] for r in con.execute(text("SELECT hole_id FROM geodb.v_collar_outside_permit"))
        }
        trans.rollback()
    assert sql_outside == _outside_permit(full_layers, extra) == set(extra)


# --- composites near the stock ---------------------------------------------------------------------


def test_composites_near_stock_match_a_numpy_distance_to_the_triangles(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    tin = _layer(full_layers, "geol_stock_tin_pl3d")
    triangles = np.array(
        [np.array(shapely.from_wkt(w).exterior.coords)[:3] for w in tin.geometries]  # type: ignore[union-attr]
    )
    comp = _layer(full_layers, "dh_composite_pt3d")
    keys = list(zip(comp.columns["hole_id"], comp.columns["from_m"], strict=True))
    points = np.array([np.array(shapely.from_wkt(w).coords[0]) for w in comp.geometries])  # type: ignore[union-attr]
    oracle = np.array([distance_to_surface(p, triangles) for p in points])
    lo, hi = (float(np.percentile(oracle, q)) for q in (25, 60))
    assert 0.0 < lo < hi
    for limit in (lo, hi):
        rows = _query(
            postgis_loaded,
            "SELECT hole_id, from_m, distance_m FROM geodb.composites_near_stock(:d)",
            d=limit,
        )
        got = {(str(h), float(f)): float(d) for h, f, d in rows}  # type: ignore[arg-type]
        # composites within DISTANCE_TOLERANCE_M of the limit may fall either side
        sure_in = {
            (str(k[0]), float(k[1]))
            for k, d in zip(keys, oracle, strict=True)
            if d <= limit - DISTANCE_TOLERANCE_M  # type: ignore[arg-type]
        }
        maybe = {
            (str(k[0]), float(k[1]))
            for k, d in zip(keys, oracle, strict=True)
            if d <= limit + DISTANCE_TOLERANCE_M  # type: ignore[arg-type]
        }
        assert sure_in <= got.keys() <= maybe
        by_key = {(str(k[0]), float(k[1])): d for k, d in zip(keys, oracle, strict=True)}  # type: ignore[arg-type]
        for key, distance in got.items():
            assert distance == pytest.approx(by_key[key], abs=DISTANCE_TOLERANCE_M), key
        assert len(sure_in) > 10  # a real selection, not an empty one


# --- QC failures by batch ---------------------------------------------------------------------------


def test_qc_failures_by_batch_match_the_pipeline_assessment(
    postgis_loaded: PostgisLoader, gis_workspace: GisWorkspace
) -> None:
    s = gis_workspace.settings
    database = gc.curated_source(s).load()
    limits = s.qaqc_thresholds().limits()
    assert limits.mislabel_sd == limits.fail_sd  # the SQL function uses one limit for both
    assessment = assess_batches(database, limits)
    batch_of = {q.sample_id: q.batch_id for q in database.qc_samples}
    failures = Counter(
        e.batch_id for e in assessment.crm_evaluations if e.status is QcStatus.FAILURE
    )
    consecutive = Counter(
        e.batch_id for e in assessment.crm_evaluations if e.status is QcStatus.CONSECUTIVE_WARNING
    )
    mislabels = Counter(m.batch_id for m in assessment.mislabels)
    blanks = Counter(batch_of[b] for b in assessment.contaminated_blanks)
    known = {c.crm_id for c in database.crms}
    inserts = Counter(
        q.batch_id for q in database.qc_samples if q.qc_type is QcType.CRM and q.crm_id in known
    )
    rows = _query(
        postgis_loaded,
        "SELECT batch_id, n_crm_inserts, n_crm_failures, n_consecutive_warnings, n_mislabels, "
        "n_contaminated_blanks, batch_failed FROM geodb.qc_failures_by_batch("
        ":warn, :fail, :mult, :cu_dl, :au_dl)",
        warn=limits.warn_sd,
        fail=limits.fail_sd,
        mult=limits.blank_multiplier,
        cu_dl=limits.cu_dl,
        au_dl=limits.au_dl,
    )
    assert {r[0] for r in rows} == set(batch_of.values())
    for batch, n_ins, n_fail, n_cons, n_mis, n_blank, failed in rows:
        assert n_ins == inserts[batch], batch
        assert n_fail == failures[batch], batch
        assert n_cons == consecutive[batch], batch
        assert n_mis == mislabels[batch], batch
        assert n_blank == blanks[batch], batch
        assert failed == (batch in assessment.failed_batches), batch
    # the dataset has real failures, mislabels and blanks to find: not a comparison of zeros
    assert assessment.failed_batches
    assert sum(r[4] for r in rows) == len(assessment.mislabels)
    assert {r[0] for r in rows if r[6]} == set(assessment.failed_batches)


def test_qc_view_uses_the_default_limits(postgis_loaded: PostgisLoader) -> None:
    assert _query(postgis_loaded, "SELECT count(*) FROM geodb.v_qc_failures_by_batch")[0][0] > 0


# --- roles and audit (AC59) --------------------------------------------------------------------------

_NEW_CRM = (
    "INSERT INTO geodb.dh_crm_tbl (crm_id, cu_cert, cu_sd, au_cert, au_sd) "
    "VALUES ('X-CRM', 1, 0.1, 1, 0.1)"
)


def test_the_read_role_can_select_but_not_write(postgis_loaded: PostgisLoader) -> None:
    with postgis_loaded.engine.connect() as con:
        trans = con.begin()
        con.exec_driver_sql("SET ROLE geodb_reader")
        assert con.execute(text("SELECT count(*) FROM geodb.dh_crm_tbl")).scalar_one() > 0
        assert (
            con.execute(text("SELECT count(*) FROM geodb.v_collar_outside_permit")).scalar_one()
            >= 0
        )
        trans.rollback()
    for statement in (
        _NEW_CRM,
        "UPDATE geodb.dh_crm_tbl SET cu_sd = cu_sd",
        "DELETE FROM geodb.dh_crm_tbl",
    ):
        with postgis_loaded.engine.connect() as con:
            trans = con.begin()
            con.exec_driver_sql("SET ROLE geodb_reader")
            with pytest.raises(ProgrammingError, match="permission denied"):
                con.exec_driver_sql(statement)
            trans.rollback()


def test_the_editor_role_writes_data_tables_but_not_code_lists(
    postgis_loaded: PostgisLoader,
) -> None:
    with postgis_loaded.engine.connect() as con:
        trans = con.begin()
        con.exec_driver_sql("SET ROLE geodb_editor")
        con.exec_driver_sql(_NEW_CRM)
        trans.rollback()
    with postgis_loaded.engine.connect() as con:
        trans = con.begin()
        con.exec_driver_sql("SET ROLE geodb_editor")
        with pytest.raises(ProgrammingError, match="permission denied"):
            con.exec_driver_sql(
                "INSERT INTO geodb.std_lithology (code, description) VALUES ('ZZZ', 'x')"
            )
        trans.rollback()


def test_an_update_changes_updated_at_and_updated_by_and_keeps_the_creation_stamp(
    postgis_loaded: PostgisLoader,
) -> None:
    select = "SELECT created_at, created_by, updated_at, updated_by FROM geodb.dh_crm_tbl WHERE crm_id = :c"
    crm = _query(postgis_loaded, "SELECT crm_id FROM geodb.dh_crm_tbl ORDER BY crm_id LIMIT 1")[0][
        0
    ]
    created_at, created_by, updated_at, updated_by = _query(postgis_loaded, select, c=crm)[0]
    assert created_at == updated_at  # a fresh row carries one stamp
    assert created_by == updated_by
    with postgis_loaded.engine.connect() as con:
        trans = con.begin()
        con.exec_driver_sql("SET ROLE geodb_editor")
        con.execute(
            text(
                "UPDATE geodb.dh_crm_tbl SET cu_sd = cu_sd * 1, created_by = 'forged', "
                "created_at = '2000-01-01' WHERE crm_id = :c"
            ),
            {"c": crm},
        )
        new = con.execute(text(select), {"c": crm}).one()
        trans.rollback()
    assert new.updated_at > updated_at
    assert new.updated_by == "geodb_editor"
    assert new.created_at == created_at  # the creation stamp cannot be forged
    assert new.created_by == created_by


def test_every_table_has_the_four_audit_columns_and_the_trigger(
    postgis_loaded: PostgisLoader,
) -> None:
    tables = {
        r[0]
        for r in _query(
            postgis_loaded, "SELECT tablename FROM pg_tables WHERE schemaname = 'geodb'"
        )
    }
    cols = Counter(
        r[0]
        for r in _query(
            postgis_loaded,
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'geodb' "
            "AND column_name IN ('created_at', 'created_by', 'updated_at', 'updated_by')",
        )
    )
    assert {t for t in tables if cols[t] != 4} == set()
    triggers = {
        r[0]
        for r in _query(
            postgis_loaded,
            "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'geodb' AND t.tgname = 'trg_audit'",
        )
    }
    assert triggers == tables


def test_roles_are_nologin_and_have_no_password(postgis_loaded: PostgisLoader) -> None:
    logins = _query(
        postgis_loaded,
        "SELECT rolname, rolcanlogin FROM pg_roles "
        "WHERE rolname IN ('geodb_reader', 'geodb_editor') ORDER BY rolname",
    )
    assert logins == [("geodb_editor", False), ("geodb_reader", False)]
    if _query(postgis_loaded, "SELECT usesuper FROM pg_user WHERE usename = current_user")[0][0]:
        passwords = _query(
            postgis_loaded,
            "SELECT rolname FROM pg_authid WHERE rolname IN ('geodb_reader', 'geodb_editor') "
            "AND rolpassword IS NOT NULL",
        )
        assert passwords == []


# --- the SRID 9490 definition (AC60) -------------------------------------------------------------------


def test_epsg_9490_transforms_like_pyproj(postgis_loaded: PostgisLoader) -> None:
    """ST_Transform to WGS 84 agrees with pyproj on the pipeline's chain within 0.5 m.

    The schema inserts a definition with an explicit null datum step when the build does not know
    EPSG:9490. A build that already knows it keeps its own definition, whose route to WGS 84
    (through DGN95) differs by about 0.2 m at the site, which is why the bound is 0.5 m and not
    1e-3 m. Areas are insensitive to a rigid shift of that size.
    """
    import pyproj

    e, n = 790000.0, 9540000.0
    lon, lat = _query(
        postgis_loaded,
        "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(:e, :n), 9490), 4326) AS g) AS t",
        e=e,
        n=n,
    )[0]
    ref_lon, ref_lat = pyproj.Transformer.from_crs(
        pyproj.CRS.from_proj4("+proj=utm +zone=50 +south +ellps=WGS84 +units=m +no_defs"),
        "EPSG:4326",
        always_xy=True,
    ).transform(e, n)
    metres = 111_000.0 * math.hypot(float(lon) - ref_lon, float(lat) - ref_lat)  # type: ignore[arg-type]
    assert metres < 0.5, metres
    proj4 = _query(
        postgis_loaded, "SELECT proj4text FROM public.spatial_ref_sys WHERE srid = 9490"
    )[0][0]
    assert proj4 is not None
