"""Composition root of the Phase 4a use cases (GIS, database, standards, targeting, maps, field)."""

from datetime import date
from pathlib import Path

from porphyry_geomodel.application.check_standards import CheckStandards
from porphyry_geomodel.application.crs_report import ReportCrsChain
from porphyry_geomodel.application.publish_gis import BuildProjectLayers, PublishGis
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.crs_chain import LegacyDatumConfig, PyprojCrsChain
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.geopackage import GeoPackagePublisher
from porphyry_geomodel.infrastructure.geopackage_inspector import PyogrioInspector
from porphyry_geomodel.infrastructure.report_sink import DirectoryReportSink
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.infrastructure.surface_store import SurfaceCsvStore
from porphyry_geomodel.infrastructure.synthetic.surface import SurfaceSurveyGenerator
from porphyry_geomodel.interfaces.settings import Settings


def build_transform(settings: Settings) -> MineGridTransform:
    """Mine grid <-> UTM similarity transform from the synthetic grid and the CRS settings."""
    g, c = settings.synth.mine_grid, settings.gis.crs
    return MineGridTransform(
        mine_e0=g.centre_e,
        mine_n0=g.centre_n,
        utm_e0=c.utm_e0,
        utm_n0=c.utm_n0,
        rotation_deg=g.rotation_deg_to_utm,
        rl_offset=g.rl_offset,
        scale=c.scale,
    )


def build_crs_chain(settings: Settings) -> PyprojCrsChain:
    """pyproj adapter with the configured legacy datum operation."""
    c = settings.gis.crs
    return PyprojCrsChain(
        c.utm_epsg,
        LegacyDatumConfig(
            geographic_epsg=c.legacy_geographic_epsg,
            projected_epsg=c.legacy_projected_epsg,
            operation_name=c.legacy_operation_name,
        ),
    )


def build_crs_report(settings: Settings) -> ReportCrsChain:
    """CRS verification use case; writes ``outputs/crs/crs_report.md``."""
    return ReportCrsChain(
        CsvDrillholeRepository(settings.paths.raw_dir),
        build_transform(settings),
        build_crs_chain(settings),
        DirectoryReportSink(settings.paths.outputs_dir / "crs"),
        settings.gis.crs.n_legacy_collars,
    )


def gis_dir(settings: Settings) -> Path:
    """Folder of the project GeoPackage, rasters and web exports."""
    return settings.paths.outputs_dir / "gis"


def gpkg_path(settings: Settings) -> Path:
    """The project GeoPackage (EPSG:32750 layers plus the regional EPSG:4326 layer)."""
    return gis_dir(settings) / settings.gis.geodb.gpkg_name


def build_surface_generator(settings: Settings) -> SurfaceSurveyGenerator:
    """Synthetic soil, rock-chip and magnetic surveys consistent with the deposit."""
    return SurfaceSurveyGenerator(settings.synth, settings.gis.surface)


def build_surface_store(settings: Settings) -> SurfaceCsvStore:
    """CSV storage of the surface surveys below ``processed_dir/surface``."""
    return SurfaceCsvStore(settings.paths.processed_dir / "surface")


def build_publisher(settings: Settings) -> GeoPackagePublisher:
    """GeoPackage publisher for the project file."""
    created = settings.gis.geodb.created
    return GeoPackagePublisher(
        gpkg_path(settings), date.fromisoformat(created) if created else None
    )


def build_layer_builder(settings: Settings) -> BuildProjectLayers:
    """Assembles the validated drillhole, geochemistry and geophysics layers."""
    return BuildProjectLayers(
        CsvDrillholeRepository(settings.paths.raw_dir),
        CsvCompositeSource(settings.paths.processed_dir),
        build_surface_store(settings),
        build_transform(settings),
        settings.gis.crs.utm_epsg,
        settings.gis.geodb.trace_step_m,
    )


def build_publish_gis(settings: Settings) -> PublishGis:
    """Publish use case: layers to the project GeoPackage."""
    return PublishGis(build_layer_builder(settings), build_publisher(settings))


def load_postgis(settings: Settings) -> dict[str, int]:
    """Create the schema and load the same layers into PostGIS (optional extra ``postgis``)."""
    import os

    from porphyry_geomodel.infrastructure.postgis import PostgisLoader

    env = settings.gis.geodb.postgis_dsn_env
    dsn = os.environ.get(env)
    if not dsn:
        raise SystemExit(f"environment variable {env} is not set (see docker/compose.postgis.yml)")
    layers, _ = build_layer_builder(settings).execute()
    loader = PostgisLoader(dsn)
    loader.reset()
    loader.create_schema()
    return loader.load(layers)


def build_standards_check() -> CheckStandards:
    """Standards check use case with the packaged code lists."""
    return CheckStandards(PyogrioInspector(), CodeListRepository().load())
