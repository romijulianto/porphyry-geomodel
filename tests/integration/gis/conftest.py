"""Fixtures for the GIS and geoscience-database integration tests (small configuration)."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_overlaps import overlay_layers
from porphyry_geomodel.application.block_layers import BlockLayerParams, BuildBlockLayers
from porphyry_geomodel.application.build_permit import permit_layers
from porphyry_geomodel.application.crs_report import CrsReport
from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.pit_constraints import (
    CONSTRAINED,
    UNCONSTRAINED,
    PitGridGeometry,
)
from porphyry_geomodel.application.pit_layers import PitShellMasks
from porphyry_geomodel.application.publish_gis import PublishResult
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
from porphyry_geomodel.infrastructure.overlay_measure import ShapelyOverlayMeasure
from porphyry_geomodel.infrastructure.pit_shells import ShapelyPitConstraints
from porphyry_geomodel.infrastructure.postgis_layers import SKIPPED_LAYERS
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces import container, geomodel_container, pit_container
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.settings import Settings
from tests.conftest import small_settings


@dataclass(frozen=True)
class GisWorkspace:
    """A fully generated small project: raw data, curated data, composites, surveys, GeoPackage."""

    settings: Settings
    crs: CrsReport
    result: PublishResult

    @property
    def gpkg(self) -> Path:
        """Path of the project GeoPackage."""
        return gc.gpkg_path(self.settings)


@pytest.fixture(scope="session")
def gis_workspace(tmp_path_factory: pytest.TempPathFactory) -> GisWorkspace:
    """Generate the small dataset, curate it and publish the GeoPackage once per test session."""
    s = small_settings(tmp_path_factory.mktemp("gis"))
    dataset = container.build_generator(s).generate(defects=True, truth=True)
    write_dataset(dataset, s.paths.raw_dir, s.paths.truth_dir)
    geomodel_container.build_curator(s).execute()  # the project database publishes curated data
    container.build_compositor(s).execute()
    store = gc.build_surface_store(s)
    store.write(gc.build_surface_generator(s).generate())
    gc.grid_survey_magnetics(s)
    crs = gc.build_crs_report(s).execute()
    result = gc.build_publish_gis(s).execute(crs)
    return GisWorkspace(s, crs, result)


def stock_dome(settings: Settings) -> SurfaceMesh:
    """A triangulated dome over the synthetic stock: an apex and four elliptical rings, 16 per ring.

    A stand-in for the contact surface of the geological model (the model step needs GemPy and is
    not run by these fixtures): same position, size and orientation as the generator's stock, so
    the composites fall at a spread of distances from it.
    """
    g, st = settings.synth.mine_grid, settings.synth.stock
    az = np.radians(st.azimuth_deg)
    rot = np.array([[np.sin(az), np.cos(az)], [np.cos(az), -np.sin(az)]])  # long axis along az
    n_seg, depths = 16, (20.0, 80.0, 150.0, 230.0)
    vertices = [[g.centre_e, g.centre_n, st.apex_rl]]
    for depth in depths:
        t = min(depth / st.growth_depth, 1.0)
        a = st.a_min + t * (st.a_max - st.a_min)
        b = st.b_min + t * (st.b_max - st.b_min)
        for k in range(n_seg):
            ang = 2.0 * np.pi * k / n_seg
            e, n = rot @ np.array([a * np.cos(ang), b * np.sin(ang)])
            vertices.append([g.centre_e + e, g.centre_n + n, st.apex_rl - depth])
    faces = [[0, 1 + k, 1 + (k + 1) % n_seg] for k in range(n_seg)]
    for ring in range(len(depths) - 1):
        lo, hi = 1 + ring * n_seg, 1 + (ring + 1) * n_seg
        for k in range(n_seg):
            k2 = (k + 1) % n_seg
            faces += [[lo + k, hi + k, hi + k2], [lo + k, hi + k2, lo + k2]]
    return SurfaceMesh("stock_contact", np.array(vertices), np.array(faces, dtype=np.int64))


class _StockOnly:
    def __init__(self, mesh: SurfaceMesh) -> None:
        self._mesh = mesh

    def load(self) -> SurfaceMesh:
        return self._mesh


class _NoBlocks:
    def load(self) -> BlockModel:
        d = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 1, 1, 1)
        return BlockModel(d, np.zeros(1, dtype=np.int8), np.zeros(1, dtype=np.int8))


class _FixedShells:
    def __init__(self, masks: PitShellMasks) -> None:
        self._masks = masks

    def load(self) -> PitShellMasks:
        return self._masks


def stand_in_pit_shells(settings: Settings) -> LayerData:
    """``bm_pit_shell_pl`` for two stand-in shells (the model and report steps are not run here).

    The unconstrained one is a square of 80 x 80 columns of 50 m around the deposit, wide enough
    to cross the permit boundary, the protection forest, the river buffer and the neighbouring
    permit; the constrained one is the same square less every column the real rasterisation of
    the four constraints forbids. Both go through the real footprint and overlap code.
    """
    g, n = settings.synth.mine_grid, 80
    grid = PitGridGeometry(
        (g.centre_e - 2000.0, g.centre_n - 2000.0, 1000.0), (50.0, 50.0, 10.0), (n, n, 1),
        np.ones(n * n, dtype=bool),
    )  # fmt: skip
    zones = pit_container.constraint_zones(settings, pit_container.ALL_CONSTRAINTS)
    forbidden = np.zeros(n * n, dtype=bool)
    for c in ShapelyPitConstraints(zones, gc.build_transform(settings)).constraints(grid.plan):
        forbidden |= c.plan
    masks = PitShellMasks(
        grid,
        {UNCONSTRAINED: np.ones(n * n, dtype=bool), CONSTRAINED: ~forbidden},
        pit_container.ALL_CONSTRAINTS,
    )
    layers = pit_container.build_pit_shell_layers(settings, _FixedShells(masks)).execute()
    return next(layer for layer in layers if layer.name == "bm_pit_shell_pl")


@pytest.fixture(scope="session")
def full_layers(gis_workspace: GisWorkspace) -> list[LayerData]:
    """Every layer the PostGIS schema has a table for: project, permit, overlays, stock TIN and
    stand-in pit shells."""
    s = gis_workspace.settings
    layers, _ = gc.build_layer_builder(s).execute(gis_workspace.crs)
    permit = gc.build_permit(s).execute()
    layers += permit_layers(permit, s.gis.crs.utm_epsg)
    zones, overlaps = gc.analyse_overlaps(s, permit)
    measure = ShapelyOverlayMeasure(gc.build_crs_chain(s), PyprojGeodesicArea())
    layers += overlay_layers(zones, overlaps, measure, s.gis.crs.utm_epsg)
    tin = BuildBlockLayers(
        _NoBlocks(),
        None,  # type: ignore[arg-type]
        None,
        gc.build_transform(s),
        s.gis.crs.utm_epsg,
        BlockLayerParams(),
        (),
        _StockOnly(stock_dome(s)),
    ).execute()
    return [*layers, *tin, stand_in_pit_shells(s)]


@pytest.fixture(scope="session")
def postgis_dsn() -> str:
    """SQLAlchemy URL of a PostGIS database; set PGM_POSTGIS_URL (done in CI) to run live tests.

    The tests never start docker themselves: without the variable they are skipped.
    """
    import os

    url = os.environ.get("PGM_POSTGIS_URL")
    if not url:
        pytest.skip("PGM_POSTGIS_URL is not set (PostGIS integration runs in CI)")
    return url


@pytest.fixture(scope="session")
def postgis_loaded(postgis_dsn: str, full_layers: list[LayerData]):  # type: ignore[no-untyped-def]
    """A PostGIS database holding every layer of ``full_layers`` (schema, roles, views and all)."""
    import time

    pytest.importorskip("sqlalchemy")
    pytest.importorskip("psycopg")
    from porphyry_geomodel.infrastructure.postgis import PostgisLoader

    loader = PostgisLoader(postgis_dsn)
    for _ in range(20):  # the container accepts connections a moment after the healthcheck
        try:
            loader.reset()
            break
        except Exception:
            time.sleep(2)
    loader.create_schema()
    counts = loader.load(full_layers)
    # the flat assay export is left out on purpose: the store tables and v_assay replace it
    assert counts == {
        layer.name: layer.n_features for layer in full_layers if layer.name not in SKIPPED_LAYERS
    }
    return loader
