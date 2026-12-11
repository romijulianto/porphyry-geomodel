"""Composition root of the Phase 2 steps."""

import json
from dataclasses import replace
from pathlib import Path

from porphyry_geomodel.application.assemble_bundle import AssembleBundle
from porphyry_geomodel.application.build_block_model import BuildBlockModel
from porphyry_geomodel.application.build_geological_model import BuildGeologicalModel, FaultPlan
from porphyry_geomodel.application.curate_database import CurateDatabase
from porphyry_geomodel.application.export_interop import ExportInterop, ImportSurface
from porphyry_geomodel.application.geomodel_ports import InteropExporter
from porphyry_geomodel.application.render_views import RenderViews
from porphyry_geomodel.domain.curation import Terrain
from porphyry_geomodel.domain.structural import StructuralParams
from porphyry_geomodel.infrastructure.csv_repository import (
    CuratedCsvRepository,
)
from porphyry_geomodel.infrastructure.curation_store import CsvCurationStore
from porphyry_geomodel.infrastructure.interop.block_csv import BlockCsvExporter
from porphyry_geomodel.infrastructure.interop.drillhole_csv import PROFILES, DrillholeCsvExporter
from porphyry_geomodel.infrastructure.interop.dxf import DxfExporter
from porphyry_geomodel.infrastructure.interop.footprint import (
    GeoJsonFootprintStore,
    ShapelyFootprintBuilder,
)
from porphyry_geomodel.infrastructure.interop.mine_grid_files import (
    JSON_NAME,
    definition_reference,
    write_definition,
)
from porphyry_geomodel.infrastructure.interop.omf_format import OmfExporter
from porphyry_geomodel.infrastructure.interop.report import MarkdownInteropReport
from porphyry_geomodel.infrastructure.interop.surpac import SurpacExporter
from porphyry_geomodel.infrastructure.interop.tsurf import TSurfExporter
from porphyry_geomodel.infrastructure.modelling.gempy_modeller import GempyModeller
from porphyry_geomodel.infrastructure.modelling.stores import (
    FileBlockModelStore,
    FileFaultSensitivityWriter,
    FileModelArtifacts,
    FileModelReportStore,
)
from porphyry_geomodel.infrastructure.modelling.surfaces import GempySurfaceExtractor
from porphyry_geomodel.infrastructure.modelling.truth_audit import SyntheticTruthAuditor
from porphyry_geomodel.infrastructure.modelling.truth_log import CsvTrueGeologyLog
from porphyry_geomodel.infrastructure.synthetic.dtm import SyntheticDtm
from porphyry_geomodel.infrastructure.viz.pyvista_renderer import PyVistaRenderer
from porphyry_geomodel.interfaces.georeference import (
    build_mine_grid_definition,
    geomagnetic_reference,
    raw_repository,
)
from porphyry_geomodel.interfaces.settings import Settings


def curated_dir(settings: Settings) -> Path:
    """Where the curated tables are written."""
    return settings.paths.processed_dir / "curated"


def terrain(settings: Settings) -> Terrain:
    """The project DTM (the synthetic ground surface with its survey error)."""
    return SyntheticDtm(settings.synth)


def curated_repository(settings: Settings) -> CuratedCsvRepository:
    """The frozen modelling extract written by ``pgm curate``.

    Everything downstream (compositing, modelling, publication) reads this one dated and versioned
    extract; none of it re-curates the raw database on the fly.
    """
    return CuratedCsvRepository(curated_dir(settings))


def build_curator(settings: Settings) -> CurateDatabase:
    """Curation use case: raw CSVs in, curated CSVs and log out."""
    return CurateDatabase(
        raw_repository(settings),
        CsvCurationStore(curated_dir(settings), settings.paths.outputs_dir / "curation"),
        replace(
            settings.modelling.curation.params(settings.qaqc_thresholds()),
            magnetic_reference=geomagnetic_reference(settings),
        ),
        terrain(settings),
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
            m.support_radius_m,
            m.field_spacing_m,
            m.topography_smoothing,
            m.depth_smoothing,
            m.stock_top_margin_m,
        ),
        settings.composite_settings(),
        StructuralParams(
            stock_neighbours=m.stock_neighbours,
            min_run_m=m.pick_min_run_m,
            padding_m=m.padding_m,
            z_padding_m=m.z_padding_m,
        ),
        FileModelReportStore(model_dir(settings), m.min_agreement, m.min_stock_f1),
        SyntheticTruthAuditor(settings.synth, m.audit_points) if audit else None,
        m.holdout_every,
        CsvTrueGeologyLog(settings.paths.truth_dir / "true_log.csv"),
        FaultPlan(method="none") if m.fault is None else m.fault.plan(),
        terrain=terrain(settings) if m.topography == "dtm" else None,
        dtm_spacing_m=m.dtm_spacing_m,
    )


def fault_sensitivity_writer(settings: Settings) -> FileFaultSensitivityWriter:
    """Where the fault position sensitivity goes (``outputs/model``)."""
    return FileFaultSensitivityWriter(model_dir(settings))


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


def exporters(
    estimation_parent_m: tuple[float, float, float] | None = None,
    mine_grid_ref: dict[str, object] | None = None,
) -> list[InteropExporter]:
    """One adapter per exchange format."""
    return [
        *(DrillholeCsvExporter(profile) for profile in PROFILES.values()),
        OmfExporter(),
        DxfExporter(),
        TSurfExporter(),
        SurpacExporter(),
        BlockCsvExporter(estimation_parent_m, mine_grid_ref),
    ]


def estimation_parent(settings: Settings) -> tuple[float, float, float] | None:
    """Parent cell of the estimate, as ``pgm estimate`` recorded it in ``block_model.json``."""
    meta_path = model_dir(settings) / "block_model.json"
    if not meta_path.exists():
        return None
    size = json.loads(meta_path.read_text(encoding="utf-8")).get("parent_block_size_m")
    if not size:
        return None
    return (float(size[0]), float(size[1]), float(size[2]))


def build_exporter(settings: Settings) -> ExportInterop:
    """Export use case with read-back verification."""
    out = interop_dir(settings)
    return ExportInterop(
        exporters(estimation_parent(settings), mine_grid_reference(settings)),
        out,
        MarkdownInteropReport(out),
    )


MINE_GRID_FOLDER = "mine_grid"


def mine_grid_reference(settings: Settings) -> dict[str, object]:
    """What the interop sidecars say about the grid: the definition copied beside them (AC90)."""
    return definition_reference(
        build_mine_grid_definition(settings), f"../{MINE_GRID_FOLDER}/{JSON_NAME}"
    )


def write_mine_grid(settings: Settings) -> list[Path]:
    """Write the definition to the committed folder and beside the interop outputs."""
    definition = build_mine_grid_definition(settings)
    published = write_definition(definition, settings.gis.mine_grid.definition_dir)
    write_definition(definition, interop_dir(settings) / MINE_GRID_FOLDER)
    return published


def build_surface_import(settings: Settings) -> ImportSurface:
    """Import use case: TSurf in, footprint and contours (GeoJSON, mine grid) out."""
    return ImportSurface(
        TSurfExporter(),
        ShapelyFootprintBuilder(),
        GeoJsonFootprintStore(interop_dir(settings) / "footprints"),
        settings.modelling.interop.contour_interval_m,
    )
