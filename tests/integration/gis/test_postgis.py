"""AC16: PostGIS enforces interval integrity. Skipped (not failed) when docker is unavailable."""

import os
import secrets
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.infrastructure.postgis import PostgisLoader
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace

pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")
ROOT = Path(__file__).resolve().parents[3]
COMPOSE = ROOT / "docker" / "compose.postgis.yml"


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=30, check=False
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(scope="module")
def dsn() -> Iterator[str]:
    """DSN from PGM_POSTGIS_DSN, or a throw-away container with a random password."""
    env = os.environ.get("PGM_POSTGIS_DSN")
    if env:
        yield env
        return
    if not _docker_ready():
        pytest.skip("docker is not available (set PGM_POSTGIS_DSN to use an existing PostGIS)")
    password = secrets.token_hex(12)
    port = 55432
    env_vars = {**os.environ, "PGM_PG_PASSWORD": password, "PGM_PG_PORT": str(port)}
    project = ["docker", "compose", "-p", "pgm-test", "-f", str(COMPOSE)]
    try:
        up = subprocess.run(
            [*project, "up", "-d", "--wait", "--wait-timeout", "180"],
            env=env_vars,
            capture_output=True,
            text=True,
            timeout=400,
            check=False,
        )
        if up.returncode != 0:
            pytest.skip(f"PostGIS container could not start: {up.stderr[-300:]}")
        yield f"postgresql+psycopg://pgm:{password}@localhost:{port}/pgm"
    finally:
        subprocess.run(
            [*project, "down", "-v"], env=env_vars, capture_output=True, timeout=120, check=False
        )


@pytest.fixture(scope="module")
def loaded(dsn: str, gis_workspace: GisWorkspace) -> PostgisLoader:
    layers, _ = gc.build_layer_builder(gis_workspace.settings).execute(gis_workspace.crs)
    loader = PostgisLoader(dsn)
    for _ in range(20):  # the container accepts connections a moment after the healthcheck
        try:
            loader.reset()
            break
        except Exception:
            time.sleep(2)
    loader.create_schema()
    counts = loader.load(layers)
    assert counts["dh_collar_pt"] == gis_workspace.result.counts["dh_collar_pt"]
    return loader


def _count(loader: PostgisLoader, table: str) -> int:
    from sqlalchemy import text

    with loader.engine.connect() as con:
        return int(con.execute(text(f"SELECT count(*) FROM geodb.{table}")).scalar_one())


def test_loaded_counts_match_the_geopackage(
    loaded: PostgisLoader, gis_workspace: GisWorkspace
) -> None:
    for table, n in gis_workspace.result.counts.items():
        assert _count(loaded, table) == n, table


def test_overlapping_assay_interval_is_rejected(loaded: PostgisLoader) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with loaded.engine.connect() as con:
        hole, lo, hi = con.execute(
            text(
                "SELECT hole_id, from_m, to_m FROM geodb.dh_assay_tbl ORDER BY hole_id, from_m LIMIT 1"
            )
        ).one()
    insert = text(
        "INSERT INTO geodb.dh_assay_tbl (sample_id, hole_id, from_m, to_m, cu_flag, au_flag) "
        "VALUES (:s, :h, :f, :t, 'ok', 'ok')"
    )
    with pytest.raises(IntegrityError, match="ex_assay_no_overlap"), loaded.engine.begin() as con:
        con.execute(
            insert, {"s": "X-OVERLAP", "h": hole, "f": float(lo) + 0.5, "t": float(hi) + 0.5}
        )
    with pytest.raises(IntegrityError, match="ck_assay_interval"), loaded.engine.begin() as con:
        con.execute(insert, {"s": "X-REVERSED", "h": hole, "f": 900.0, "t": 899.0})
    with pytest.raises(IntegrityError, match="foreign key"), loaded.engine.begin() as con:
        con.execute(insert, {"s": "X-ORPHAN", "h": "NO-SUCH-HOLE", "f": 1.0, "t": 2.0})


def test_unknown_lithology_code_is_rejected(loaded: PostgisLoader) -> None:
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
        loaded.load([bad])


def test_geometry_srid_is_enforced(loaded: PostgisLoader) -> None:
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
        loaded.load([layer])
