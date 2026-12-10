"""Composition root of the Phase 3 steps (estimation, validation, resource report)."""

from pathlib import Path

from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.fit_variograms import FitVariograms
from porphyry_geomodel.application.report_resources import ReportResources
from porphyry_geomodel.application.validate_estimate import ValidateEstimate
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.csv_repository import CuratedDataMissingError
from porphyry_geomodel.infrastructure.estimation.estimators import (
    InverseDistanceEstimator,
    LocalOrdinaryKriging,
    NearestNeighbourEstimator,
)
from porphyry_geomodel.infrastructure.estimation.stores import (
    FileGradeBlockStore,
    FileVariogramStore,
    NpzTruthSource,
)
from porphyry_geomodel.infrastructure.estimation.variography import GstoolsVariogramFitter
from porphyry_geomodel.infrastructure.estimation.writers import (
    FileEdaWriter,
    FileResourceWriter,
    FileValidationWriter,
)
from porphyry_geomodel.interfaces.geomodel_container import curated_repository, model_dir
from porphyry_geomodel.interfaces.settings import Settings


def estimation_dir(settings: Settings) -> Path:
    """Where the estimation outputs go."""
    return settings.paths.outputs_dir / "estimation"


def build_domain_analysis(settings: Settings) -> AnalyseDomains:
    """Domaining, capping, declustering and statistics of the composites."""
    c = settings.composite
    return AnalyseDomains(
        CsvCompositeSource(settings.paths.processed_dir),
        settings.estimation.eda_params(c.cap_cu_percentile, c.cap_au_percentile, c.cap_min_count),
        FileEdaWriter(estimation_dir(settings)),
    )


def build_variogram_fit(settings: Settings) -> FitVariograms:
    """Variography with the gstools-based fitter."""
    return FitVariograms(
        GstoolsVariogramFitter(),
        settings.estimation.variography_params(settings.synth.seed),
        FileVariogramStore(estimation_dir(settings) / "variograms"),
    )


def build_grade_store(settings: Settings) -> FileGradeBlockStore:
    """The block model with grade columns."""
    return FileGradeBlockStore(model_dir(settings))


def low_confidence_holes(settings: Settings) -> frozenset[str]:
    """Holes whose orientation is the plan (curation flag): their blocks are capped in class."""
    try:
        database = curated_repository(settings).load()
    except CuratedDataMissingError:
        return frozenset()  # estimation without a curation run: nothing is flagged
    return frozenset(c.hole_id for c in database.collars if c.survey_confidence == "LOW")


def build_estimator(settings: Settings) -> EstimateGrades:
    """Estimation use case with OK, NN and IDW."""
    e = settings.estimation
    return EstimateGrades(
        {
            "ok": LocalOrdinaryKriging(),
            "nn": NearestNeighbourEstimator(),
            "idw": InverseDistanceEstimator(),
        },
        e.search_rule(),
        e.resource_params(),
        low_confidence_holes(settings),
    )


def build_validation(settings: Settings) -> ValidateEstimate:
    """Validation with the true field when it exists."""
    truth_path = settings.paths.truth_dir / "true_field.npz"
    e = settings.estimation
    return ValidateEstimate(
        NpzTruthSource(truth_path) if truth_path.exists() else None,
        e.validation_params(),
        FileValidationWriter(estimation_dir(settings), e.validation.min_swath_count),
    )


def build_resource_report(settings: Settings) -> ReportResources:
    """Resource report from the graded block model."""
    e = settings.estimation
    out = estimation_dir(settings)
    return ReportResources(
        build_grade_store(settings),
        e.resource_params(),
        FileResourceWriter(out, out / "validation.json", e.ofr_file),
    )
