"""Composition root of the Phase 4a use cases (GIS, database, standards, targeting, maps, field)."""

from porphyry_geomodel.application.crs_report import ReportCrsChain
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.crs_chain import LegacyDatumConfig, PyprojCrsChain
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.report_sink import DirectoryReportSink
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
