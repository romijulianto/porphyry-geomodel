"""Composition root: wires adapters into use cases from the settings."""

from pathlib import Path

from porphyry_geomodel.application.composite_assays import CompositeAssays
from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.application.validate_database import ValidateDatabase
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeStore
from porphyry_geomodel.infrastructure.permit_containment import ShapelyPermitContainment
from porphyry_geomodel.infrastructure.qaqc_actions_store import CsvQaqcActionStore
from porphyry_geomodel.infrastructure.qaqc_charts import MatplotlibQaqcCharts
from porphyry_geomodel.infrastructure.reports import FileValidationReportWriter
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.geomodel_container import curated_repository, terrain
from porphyry_geomodel.interfaces.georeference import build_delivery_frame, raw_repository
from porphyry_geomodel.interfaces.settings import Settings


def build_generator(settings: Settings) -> SyntheticPorphyryGenerator:
    """The synthetic data generator, delivering collars and readings as the surveyors do."""
    return SyntheticPorphyryGenerator(settings.synth, build_delivery_frame(settings))


def build_validator(
    settings: Settings, raw_dir: Path | None = None, report_dir: Path | None = None
) -> ValidateDatabase:
    """Validation use case reading the raw CSV directory (collars are tested against the permit).

    ``raw_dir`` replaces ``paths.raw_dir`` and ``report_dir`` replaces ``outputs/validation`` (the
    blind defect run validates a database of its own).
    """
    permit = ShapelyPermitContainment(
        gc.build_permit(settings).execute().outline_utm, gc.build_transform(settings)
    )
    return ValidateDatabase(
        raw_repository(settings, raw_dir),
        FileValidationReportWriter(report_dir or settings.paths.outputs_dir / "validation"),
        default_rules(
            terrain(settings),
            settings.modelling.curation.elevation_threshold_m,
            settings.validation.thresholds(),
            permit,
        ),
    )


def build_qaqc_review(settings: Settings) -> ReviewQaqc:
    """QA/QC review use case with matplotlib charts under ``outputs/qaqc``."""
    q = settings.qaqc
    return ReviewQaqc(
        raw_repository(settings),
        MatplotlibQaqcCharts(
            settings.paths.outputs_dir / "qaqc",
            q.warn_sd,
            q.fail_sd,
            q.duplicate_hard_max,
            {"field": q.field_hard_max, "coarse": q.coarse_hard_max, "pulp": q.pulp_hard_max},
        ),
        settings.qaqc_thresholds(),
        CsvQaqcActionStore(settings.paths.outputs_dir / "qaqc"),
    )


def build_compositor(settings: Settings) -> CompositeAssays:
    """Compositing use case on the curated database, writing to ``data/processed``."""
    return CompositeAssays(
        curated_repository(settings),
        CsvCompositeStore(settings.paths.processed_dir),
        settings.composite_settings(),
    )
