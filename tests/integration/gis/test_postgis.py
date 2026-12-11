"""AC16: PostGIS enforces interval integrity. Skipped (not failed) without PGM_POSTGIS_URL."""

import math
from datetime import date

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.domain.assay_store import AnalysisResult, ResultType, best_values
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.infrastructure.postgis import PostgisLoader, UnknownLayerError
from porphyry_geomodel.infrastructure.postgis_layers import SKIPPED_LAYERS


def _count(loader: PostgisLoader, table: str) -> int:
    from sqlalchemy import text

    with loader.engine.connect() as con:
        return int(con.execute(text(f"SELECT count(*) FROM geodb.{table}")).scalar_one())


def test_every_layer_is_loaded_with_its_feature_count(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    """AC58: project, QC, register, permit, overlay and stock layers all land in their tables."""
    for layer in full_layers:
        if layer.name in SKIPPED_LAYERS:
            continue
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


def test_overlapping_sample_interval_is_rejected(postgis_loaded: PostgisLoader) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with postgis_loaded.engine.connect() as con:
        hole, lo, hi = con.execute(
            text(
                "SELECT hole_id, from_m, to_m FROM geodb.dh_sample_tbl ORDER BY hole_id, from_m LIMIT 1"
            )
        ).one()
    insert = text(
        "INSERT INTO geodb.dh_sample_tbl (sample_id, hole_id, from_m, to_m, sample_status) "
        "VALUES (:s, :h, :f, :t, 'ASSAYED')"
    )
    with (
        pytest.raises(IntegrityError, match="ex_sample_no_overlap"),
        postgis_loaded.engine.begin() as con,
    ):
        con.execute(
            insert, {"s": "X-OVERLAP", "h": hole, "f": float(lo) + 0.5, "t": float(hi) + 0.5}
        )
    with (
        pytest.raises(IntegrityError, match="ck_sample_interval"),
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
        "UPDATE geodb.dh_result_tbl SET value_flag = 'maybe' WHERE result_id = "
        "(SELECT result_id FROM geodb.dh_result_tbl LIMIT 1)"
    )
    with pytest.raises(IntegrityError, match="value_flag"), postgis_loaded.engine.begin() as con:
        con.execute(bad_flag)
    bad_dl = text(
        "UPDATE geodb.dh_result_tbl SET detection_limit = 0 WHERE result_id = "
        "(SELECT result_id FROM geodb.dh_result_tbl LIMIT 1)"
    )
    with (
        pytest.raises(IntegrityError, match="detection_limit"),
        postgis_loaded.engine.begin() as con,
    ):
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


# --- the assay store: sample, dispatch, result and the best-value view (AC97, AC99) -----------------


def _stored_results(loader: PostgisLoader) -> list[AnalysisResult]:
    """Every result as PostGIS holds it (so rounding to numeric(10, 5) is already in the value)."""
    from sqlalchemy import text

    with loader.engine.connect() as con:
        rows = con.execute(
            text(
                "SELECT result_id, sample_id, element, value, value_flag, unit, detection_limit, "
                "method, batch_id, certificate_no, result_type, received_on, reported_on, qc_status "
                "FROM geodb.dh_result_tbl"
            )
        ).all()
    return [
        AnalysisResult(
            result_id=r[0],
            sample_id=r[1],
            element=r[2],
            value=None if r[3] is None else float(r[3]),
            flag=ValueFlag(r[4]),
            unit=r[5],
            detection_limit=float(r[6]),
            method=r[7] or "",
            batch_id=r[8],
            certificate_no=r[9] or "",
            result_type=ResultType(r[10]),
            received_on=r[11],
            reported_on=r[12],
            qc_status=r[13],
        )
        for r in rows
    ]


def _view_rows(loader: PostgisLoader) -> dict[tuple[str, str], tuple[str, float | None, str, str]]:
    from sqlalchemy import text

    with loader.engine.connect() as con:
        rows = con.execute(
            text("SELECT sample_id, element, result_id, value, flag, rule FROM geodb.v_best_value")
        ).all()
    return {(r[0], r[1]): (r[2], None if r[3] is None else float(r[3]), r[4], r[5]) for r in rows}


def test_v_best_value_equals_the_python_rule_on_the_loaded_store(
    postgis_loaded: PostgisLoader,
) -> None:
    """AC99: the exact set of chosen result ids, values within 1e-9, the same rule names."""
    expected = {(b.sample_id, b.element): b for b in best_values(_stored_results(postgis_loaded))}
    got = _view_rows(postgis_loaded)
    assert got.keys() == expected.keys()
    assert {k: v[0] for k, v in got.items()} == {k: b.result_id for k, b in expected.items()}
    assert {k: v[3] for k, v in got.items()} == {k: b.rule for k, b in expected.items()}
    for key, b in expected.items():
        value = got[key][1]
        assert (value is None) == (b.value is None), key
        if b.value is not None and value is not None:
            assert abs(value - b.value) < 1e-9, key
    assert any(v[3] == "accepted_reassay" for v in got.values()), "no re-assay was chosen"


def test_v_best_value_matches_the_values_the_pipeline_published(
    postgis_loaded: PostgisLoader, full_layers: list[LayerData]
) -> None:
    """The published flat export, dh_assay_tbl, and v_assay say the same (to the 5 decimals stored)."""
    from sqlalchemy import text

    assay = next(layer for layer in full_layers if layer.name == "dh_assay_tbl")
    with postgis_loaded.engine.connect() as con:
        rows = con.execute(
            text("SELECT sample_id, cu_pct, au_ppm, cu_source, au_source FROM geodb.v_assay")
        ).all()
        n_samples = con.execute(text("SELECT count(*) FROM geodb.dh_sample_tbl")).scalar_one()
    assert len(rows) == n_samples == assay.n_features
    by_sample = {r[0]: r for r in rows}
    cols = assay.columns
    for i, sample_id in enumerate(cols["sample_id"]):
        row = by_sample[str(sample_id)]
        for k, name in ((1, "cu_pct"), (2, "au_ppm")):
            want = cols[name][i]
            if want is None or (isinstance(want, float) and math.isnan(want)):
                assert row[k] is None, (sample_id, name)
            else:
                assert row[k] is not None, (sample_id, name)
                assert abs(float(row[k]) - float(want)) < 6e-6, (sample_id, name)  # type: ignore[arg-type]
        assert (row[3], row[4]) == (cols["cu_source"][i], cols["au_source"][i]), sample_id


def test_v_best_value_applies_every_branch_of_the_priority_rule(
    postgis_loaded: PostgisLoader,
) -> None:
    """Constructed samples (rolled back afterwards) cover each branch against the Python rule."""
    from sqlalchemy import text

    with postgis_loaded.engine.connect() as con:
        hole = con.execute(
            text("SELECT hole_id FROM geodb.dh_collar_pt3d ORDER BY hole_id LIMIT 1")
        ).scalar_one()
    d = date
    scenario: list[tuple[str, str, str, str, float | None, str, date | None]] = [
        # (result_id, sample, element, type, value, flag, reported)
        ("Z-001", "ZS1", "cu", "original", 0.50, "ok", d(2025, 1, 1)),
        ("Z-002", "ZS1", "cu", "reassay", 0.60, "ok", d(2025, 3, 1)),
        ("Z-003", "ZS1", "cu", "reassay", 0.70, "ok", d(2025, 4, 1)),  # the latest one wins
        ("Z-004", "ZS2", "cu", "original", None, "quarantined", d(2025, 1, 1)),
        ("Z-005", "ZS2", "cu", "reassay", 0.30, "ok", d(2025, 3, 1)),  # replaces a quarantine
        ("Z-006", "ZS3", "cu", "original", 0.40, "ok", d(2025, 1, 1)),
        ("Z-007", "ZS3", "cu", "reassay", None, "quarantined", d(2025, 3, 1)),  # never chosen
        ("Z-008", "ZS4", "cu", "original", None, "sentinel", d(2025, 1, 1)),  # no value
        ("Z-009", "ZS5", "cu", "original", 0.20, "ok", d(2025, 1, 1)),
        ("Z-010", "ZS5", "cu", "umpire", 0.90, "ok", d(2025, 5, 1)),  # a check, never chosen
        ("Z-011", "ZS5", "cu", "duplicate", 0.95, "ok", d(2025, 1, 1)),  # a check, never chosen
        ("Z-012", "ZS6", "cu", "original", 0.10, "ok", d(2025, 1, 1)),
        ("Z-013", "ZS6", "cu", "reassay", 0.11, "ok", d(2025, 3, 1)),
        ("Z-014", "ZS6", "cu", "reassay", 0.12, "ok", d(2025, 3, 1)),  # same day: result_id decides
        ("Z-015", "ZS7", "cu", "original", 0.001, "below_detection", d(2025, 1, 1)),
        ("Z-016", "ZS8", "cu", "original", 0.05, "ok", None),
        ("Z-017", "ZS8", "cu", "reassay", 0.06, "ok", None),  # no date: still a re-assay
        ("Z-018", "ZS8", "cu", "reassay", 0.07, "ok", d(2025, 2, 1)),  # a date beats no date
    ]
    samples = sorted({r[1] for r in scenario})
    insert_sample = text(
        "INSERT INTO geodb.dh_sample_tbl (sample_id, hole_id, from_m, to_m, sample_status) "
        "VALUES (:s, :h, :f, :t, 'ASSAYED')"
    )
    insert_dispatch = text(
        "INSERT INTO geodb.dh_dispatch_tbl (sample_id, batch_id, laboratory) VALUES (:s, :b, 'LFN')"
    )
    insert_result = text(
        "INSERT INTO geodb.dh_result_tbl (result_id, sample_id, element, value, value_flag, unit, "
        "detection_limit, batch_id, result_type, reported_on, qc_status) "
        "VALUES (:r, :s, :e, :v, :fl, 'pct', 0.001, 'ZB', :t, :d, 'accepted')"
    )
    expected_input: list[AnalysisResult] = []
    with postgis_loaded.engine.connect() as con:
        tx = con.begin()
        try:
            for k, s in enumerate(samples):
                con.execute(
                    insert_sample, {"s": s, "h": hole, "f": 9000.0 + 2 * k, "t": 9001.0 + 2 * k}
                )
                con.execute(insert_dispatch, {"s": s, "b": "ZB"})
            for rid, s, e, t, v, fl, rep in scenario:
                con.execute(
                    insert_result, {"r": rid, "s": s, "e": e, "v": v, "fl": fl, "t": t, "d": rep}
                )
                expected_input.append(
                    AnalysisResult(
                        rid,
                        s,
                        e,
                        v,
                        ValueFlag(fl),
                        "pct",
                        0.001,
                        "",
                        "ZB",
                        "",
                        ResultType(t),
                        None,
                        rep,
                    )
                )
            view = {
                (r[0], r[1]): (r[2], None if r[3] is None else float(r[3]), r[4], r[5])
                for r in con.execute(
                    text(
                        "SELECT sample_id, element, result_id, value, flag, rule "
                        "FROM geodb.v_best_value WHERE sample_id LIKE 'ZS%'"
                    )
                ).all()
            }
        finally:
            tx.rollback()
    expected = {(b.sample_id, b.element): b for b in best_values(expected_input)}
    assert view.keys() == expected.keys()
    for key, b in expected.items():
        assert view[key][0] == b.result_id, key
        assert view[key][2] == b.flag.value, key
        assert view[key][3] == b.rule, key
        assert (view[key][1] is None) == (b.value is None), key
        got_value = view[key][1]
        if b.value is not None and got_value is not None:
            assert abs(got_value - b.value) < 1e-9, key
    chosen = {k[0]: v[0] for k, v in view.items()}
    assert chosen == {
        "ZS1": "Z-003",
        "ZS2": "Z-005",
        "ZS3": "Z-006",
        "ZS4": "Z-008",
        "ZS5": "Z-009",
        "ZS6": "Z-014",
        "ZS7": "Z-015",
        "ZS8": "Z-018",
    }


def test_store_constraints_reject_bad_rows(postgis_loaded: PostgisLoader) -> None:
    """AC97: dispatch before result, one original per element, unit follows element."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with postgis_loaded.engine.connect() as con:
        sample, element, batch = con.execute(
            text(
                "SELECT sample_id, element, batch_id FROM geodb.dh_result_tbl "
                "WHERE result_type = 'original' ORDER BY result_id LIMIT 1"
            )
        ).one()
    insert = text(
        "INSERT INTO geodb.dh_result_tbl (result_id, sample_id, element, value, value_flag, unit, "
        "detection_limit, batch_id, result_type, qc_status) "
        "VALUES (:r, :s, :e, 0.1, 'ok', :u, 0.001, :b, :t, 'accepted')"
    )
    unit = "pct" if element == "cu" else "ppm"
    row = {"r": "X-1", "s": sample, "e": element, "u": unit, "b": batch, "t": "reassay"}

    def rejected(match: str, statement: object, params: dict[str, object]) -> None:
        with pytest.raises(IntegrityError, match=match), postgis_loaded.engine.begin() as con:
            con.execute(statement, params)

    rejected("uq_result_one_original", insert, {**row, "t": "original"})
    rejected("fk_result_dispatch", insert, {**row, "b": "NEVER-SENT"})
    rejected("ck_result_unit", insert, {**row, "u": "ppm" if unit == "pct" else "pct"})
    rejected("foreign key", insert, {**row, "t": "guess"})
    rejected(
        "foreign key",
        text(
            "INSERT INTO geodb.dh_dispatch_tbl (sample_id, batch_id, laboratory) "
            "VALUES ('NO-SUCH-SAMPLE', 'B1', 'LFN')"
        ),
        {},
    )
