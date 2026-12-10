"""Composition root: wires adapters into use cases from the settings."""

from porphyry_geomodel.application.composite_assays import CompositeAssays
from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.application.validate_database import ValidateDatabase
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeStore
from porphyry_geomodel.infrastructure.qaqc_actions_store import CsvQaqcActionStore
from porphyry_geomodel.infrastructure.qaqc_charts import MatplotlibQaqcCharts
from porphyry_geomodel.infrastructure.reports import FileValidationReportWriter
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from porphyry_geomodel.interfaces.geomodel_container import curated_repository, terrain
from porphyry_geomodel.interfaces.georeference import build_delivery_frame, raw_repository
from porphyry_geomodel.interfaces.settings import Settings


def build_generator(settings: Settings) -> SyntheticPorphyryGenerator:
    """The synthetic data generator, delivering collars and readings as the surveyors do."""
    return SyntheticPorphyryGenerator(settings.synth, build_delivery_frame(settings))


def build_validator(settings: Settings) -> ValidateDatabase:
    """Validation use case reading the raw CSV directory."""
    return ValidateDatabase(
        raw_repository(settings),
        FileValidationReportWriter(settings.paths.outputs_dir / "validation"),
        default_rules(terrain(settings), settings.modelling.curation.elevation_threshold_m),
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
