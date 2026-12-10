"""Composition root of the Phase 2 steps."""

from pathlib import Path

from porphyry_geomodel.application.assemble_bundle import AssembleBundle
from porphyry_geomodel.application.build_block_model import BuildBlockModel
from porphyry_geomodel.application.build_geological_model import BuildGeologicalModel
from porphyry_geomodel.application.curate_database import CurateDatabase, CuratedRepository
from porphyry_geomodel.application.export_interop import ExportInterop, ImportSurface
from porphyry_geomodel.application.geomodel_ports import InteropExporter
from porphyry_geomodel.application.render_views import RenderViews
from porphyry_geomodel.domain.structural import StructuralParams
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.curation_store import CsvCurationStore
from porphyry_geomodel.infrastructure.interop.block_csv import BlockCsvExporter
from porphyry_geomodel.infrastructure.interop.drillhole_csv import PROFILES, DrillholeCsvExporter
from porphyry_geomodel.infrastructure.interop.dxf import DxfExporter
from porphyry_geomodel.infrastructure.interop.footprint import (
    GeoJsonFootprintStore,
    ShapelyFootprintBuilder,
)
from porphyry_geomodel.infrastructure.interop.omf_format import OmfExporter
from porphyry_geomodel.infrastructure.interop.report import MarkdownInteropReport
from porphyry_geomodel.infrastructure.interop.surpac import SurpacExporter
from porphyry_geomodel.infrastructure.interop.tsurf import TSurfExporter
from porphyry_geomodel.infrastructure.modelling.gempy_modeller import GempyModeller
from porphyry_geomodel.infrastructure.modelling.stores import (
    FileBlockModelStore,
    FileModelArtifacts,
    FileModelReportStore,
)
from porphyry_geomodel.infrastructure.modelling.surfaces import GempySurfaceExtractor
from porphyry_geomodel.infrastructure.modelling.truth_audit import SyntheticTruthAuditor
from porphyry_geomodel.infrastructure.viz.pyvista_renderer import PyVistaRenderer
from porphyry_geomodel.interfaces.settings import Settings


def curated_dir(settings: Settings) -> Path:
    """Where the curated tables are written."""
    return settings.paths.processed_dir / "curated"


def curated_repository(settings: Settings) -> CuratedRepository:
    """The raw CSV database seen through the curation rules."""
    return CuratedRepository(
        CsvDrillholeRepository(settings.paths.raw_dir),
        settings.modelling.curation.params(settings.detection_limits()),
    )


def build_curator(settings: Settings) -> CurateDatabase:
    """Curation use case: raw CSVs in, curated CSVs and log out."""
    return CurateDatabase(
        CsvDrillholeRepository(settings.paths.raw_dir),
        CsvCurationStore(curated_dir(settings), settings.paths.outputs_dir / "curation"),
        settings.modelling.curation.params(settings.detection_limits()),
    )


def model_dir(settings: Settings) -> Path:
    """Where the geological model outputs go."""
    return settings.paths.outputs_dir / "model"


def build_geological_model(settings: Settings, audit: bool = True) -> BuildGeologicalModel:
    """Model use case on the curated database (GemPy, with the synthetic truth audit)."""
    m = settings.modelling.model
    return BuildGeologicalModel(
        curated_repository(settings),
        GempyModeller(
            m.support_radius_m, m.field_spacing_m, m.topography_smoothing, m.depth_smoothing
        ),
        settings.composite_settings(),
        StructuralParams(
            stock_neighbours=m.stock_neighbours, padding_m=m.padding_m, z_padding_m=m.z_padding_m
        ),
        FileModelReportStore(model_dir(settings), m.min_agreement),
        SyntheticTruthAuditor(settings.synth, m.audit_points) if audit else None,
        m.holdout_every,
    )


def build_block_model(settings: Settings) -> BuildBlockModel:
    """Block model use case writing to ``outputs/model``."""
    b = settings.modelling.block
    return BuildBlockModel(
        build_geological_model(settings, audit=False),
        b.size,
        GempySurfaceExtractor(b.surface_spacing_m),
        FileBlockModelStore(model_dir(settings)),
    )


def interop_dir(settings: Settings) -> Path:
    """Where the exchange files go."""
    return settings.paths.outputs_dir / "interop"


def figures_dir(settings: Settings) -> Path:
    """Where the 3D figures go."""
    return settings.paths.outputs_dir / "figures" / "3d"


def viewer_dir(settings: Settings) -> Path:
    """Where the interactive viewer goes."""
    return settings.paths.outputs_dir / "site" / "viewer"


def assembler(settings: Settings) -> AssembleBundle:
    """Curated drillholes plus the model surfaces and block model written by the model steps."""
    return AssembleBundle(
        curated_repository(settings),
        FileModelArtifacts(model_dir(settings)),
        trace_step_m=settings.modelling.interop.trace_step_m,
    )


def build_renderer(settings: Settings) -> RenderViews:
    """View use case."""
    return RenderViews(
        assembler(settings),
        PyVistaRenderer(
            figures_dir(settings), viewer_dir(settings), settings.modelling.viz.cu_max_pct
        ),
    )


def exporters() -> list[InteropExporter]:
    """One adapter per exchange format."""
    return [
        *(DrillholeCsvExporter(profile) for profile in PROFILES.values()),
        OmfExporter(),
        DxfExporter(),
        TSurfExporter(),
        SurpacExporter(),
        BlockCsvExporter(),
    ]


def build_exporter(settings: Settings) -> ExportInterop:
    """Export use case with read-back verification."""
    out = interop_dir(settings)
    return ExportInterop(exporters(), out, MarkdownInteropReport(out))


def build_surface_import(settings: Settings) -> ImportSurface:
    """Import use case: TSurf in, footprint and contours (GeoJSON, mine grid) out."""
    return ImportSurface(
        TSurfExporter(),
        ShapelyFootprintBuilder(),
        GeoJsonFootprintStore(interop_dir(settings) / "footprints"),
        settings.modelling.interop.contour_interval_m,
    )
