"""Fixtures for the GIS and geoscience-database integration tests (small configuration)."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from porphyry_geomodel.application.crs_report import CrsReport
from porphyry_geomodel.application.publish_gis import PublishResult
from porphyry_geomodel.infrastructure.mag_grid import grid_magnetics
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces import container, geomodel_container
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
    dataset = SyntheticPorphyryGenerator(s.synth).generate(defects=True, truth=True)
    write_dataset(dataset, s.paths.raw_dir, s.paths.truth_dir)
    geomodel_container.build_curator(s).execute()  # the project database publishes curated data
    container.build_compositor(s).execute()
    store = gc.build_surface_store(s)
    store.write(gc.build_surface_generator(s).generate())
    grid_magnetics(
        store.magnetics(),
        gc.build_transform(s),
        s.gis.crs.utm_epsg,
        s.gis.surface.mag.grid_cell_m,
        gc.gis_dir(s) / "geophys_mag_tmi.tif",
    )
    crs = gc.build_crs_report(s).execute()
    result = gc.build_publish_gis(s).execute(crs)
    return GisWorkspace(s, crs, result)
