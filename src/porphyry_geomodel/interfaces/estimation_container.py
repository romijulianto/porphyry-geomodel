"""Composition root of the Phase 3 steps (estimation, validation, resource report)."""

from dataclasses import replace
from pathlib import Path

from porphyry_geomodel.application.analyse_contacts import AnalyseContacts
from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.analyse_neighbourhood import AnalyseNeighbourhood
from porphyry_geomodel.application.compare_orientations import CompareOrientations
from porphyry_geomodel.application.define_halo import DefineProximalHalo
from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.estimate_grades import EstimateGrades
from porphyry_geomodel.application.estimation_models import ResourceParams, SequentialCuPlan
from porphyry_geomodel.application.fit_variograms import FitVariograms
from porphyry_geomodel.application.report_resources import ReportResources
from porphyry_geomodel.application.sequential_copper import locate_sequential_copper
from porphyry_geomodel.application.validate_estimate import ValidateEstimate
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.density import density_samples_by_domain, summarise_densities
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.csv_repository import CuratedDataMissingError
from porphyry_geomodel.infrastructure.estimation.distance import EuclideanDistanceTransform
from porphyry_geomodel.infrastructure.estimation.estimators import (
    InverseDistanceEstimator,
    KrigingNeighbourhoodProbe,
    LocalOrdinaryKriging,
    NearestNeighbourEstimator,
)
from porphyry_geomodel.infrastructure.estimation.pit_solver import MaxFlowClosureSolver
from porphyry_geomodel.infrastructure.estimation.plan_writers import (
    FileContactWriter,
    FileHaloWriter,
    FileKnaWriter,
    FileOrientationWriter,
)
from porphyry_geomodel.infrastructure.estimation.stores import (
    CsvDuplicateSource,
    FileGradeBlockStore,
    FileVariogramStore,
    NpzTruthSource,
)
from porphyry_geomodel.infrastructure.estimation.variography import CorrelogramVariogramFitter
from porphyry_geomodel.infrastructure.estimation.writers import (
    FileEdaWriter,
    FileResourceWriter,
    FileValidationWriter,
)
from porphyry_geomodel.interfaces.geomodel_container import curated_repository, model_dir
from porphyry_geomodel.interfaces.pit_container import build_pit_constraints
from porphyry_geomodel.interfaces.settings import Settings


def estimation_dir(settings: Settings) -> Path:
    """Where the estimation outputs go."""
    return settings.paths.outputs_dir / "estimation"


def build_domain_analysis(settings: Settings) -> AnalyseDomains:
    """Domaining, capping, declustering and statistics of the composites."""
    c = settings.composite
    return AnalyseDomains(
        CsvCompositeSource(settings.paths.processed_dir),
        settings.estimation.eda_params(c.length_m),
        FileEdaWriter(estimation_dir(settings)),
    )


def build_variogram_fit(settings: Settings) -> FitVariograms:
    """Variography: fans, standardised variograms, downhole nugget and duplicate floor."""
    raw = settings.paths.raw_dir
    duplicates = CsvDuplicateSource(raw) if (raw / "qc.csv").exists() else None
    return FitVariograms(
        CorrelogramVariogramFitter(),
        settings.estimation.variography_params(settings.synth.seed),
        FileVariogramStore(estimation_dir(settings) / "variograms"),
        duplicates,
    )


def build_contact_analysis(settings: Settings) -> AnalyseContacts:
    """Grade against distance to the POR / HALO contact; hard or soft boundary."""
    return AnalyseContacts(
        settings.estimation.contact_params(), FileContactWriter(estimation_dir(settings))
    )


def build_contact_analyses(settings: Settings, halo_split: bool) -> list[AnalyseContacts]:
    """The stock contact and, with the proximal halo split off, the proximal / distal one."""
    if not halo_split:
        return [build_contact_analysis(settings)]
    params = settings.estimation.contact_params()
    a, b = params.pair
    stock = replace(params, pair=(a, "HALO_PROX") if b == "HALO_HYP" else params.pair)
    halo = replace(params, pair=settings.estimation.contact.halo_pair)
    out = estimation_dir(settings)
    return [
        AnalyseContacts(stock, FileContactWriter(out)),
        AnalyseContacts(halo, FileContactWriter(out, "halo_contact")),
    ]


def build_halo_definition(settings: Settings) -> DefineProximalHalo | None:
    """Proximal-halo split (``None`` when disabled)."""
    e = settings.estimation
    if not e.halo.enabled:
        return None
    return DefineProximalHalo(
        EuclideanDistanceTransform(), e.halo_params(), FileHaloWriter(estimation_dir(settings))
    )


def build_orientation_test(
    settings: Settings, fitting: FitVariograms
) -> CompareOrientations | None:
    """Fan against geological orientation by leave-one-hole-out (``None`` when disabled)."""
    e = settings.estimation
    params = e.orientation_params()
    if not params.enabled:
        return None
    return CompareOrientations(
        fitting,
        LocalOrdinaryKriging(),
        e.search_rule(),
        params,
        FileOrientationWriter(estimation_dir(settings)),
    )


def build_neighbourhood_analysis(settings: Settings) -> AnalyseNeighbourhood | None:
    """Kriging neighbourhood analysis (``None`` when disabled)."""
    e = settings.estimation
    if not e.kna.enabled:
        return None
    return AnalyseNeighbourhood(
        KrigingNeighbourhoodProbe(),
        e.search_rule(),
        e.kna_params(settings.synth.seed),
        FileKnaWriter(estimation_dir(settings)),
    )


def build_grade_store(settings: Settings) -> FileGradeBlockStore:
    """The block model with grade columns."""
    return FileGradeBlockStore(model_dir(settings))


def _curated(settings: Settings) -> DrillholeDatabase | None:
    """The curated database, or ``None`` when estimation runs without a curation run."""
    try:
        return curated_repository(settings).load()
    except CuratedDataMissingError:
        return None


def low_confidence_holes(settings: Settings) -> frozenset[str]:
    """Holes whose orientation is the plan (curation flag): their blocks are capped in class."""
    database = _curated(settings)
    if database is None:
        return frozenset()  # nothing is flagged
    return frozenset(c.hole_id for c in database.collars if c.survey_confidence == "LOW")


def resource_params(settings: Settings) -> ResourceParams:
    """Resource parameters with the measured densities of the curated density table.

    A domain with fewer than ``density_min_measurements`` measurements keeps its assumed density;
    without a curation run every domain does.
    """
    params = settings.estimation.resource_params()
    database = _curated(settings)
    if database is None:
        return params
    minimum = settings.estimation.resource.density_min_measurements
    samples = density_samples_by_domain(database.densities, database.lithologies)
    measured = summarise_densities(samples, minimum)
    density = replace(params.density, measured=measured, min_measurements=minimum)
    return replace(params, density=density)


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
        resource_params(settings),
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
        LocalOrdinaryKriging(),
    )


def sequential_copper_plan(settings: Settings) -> SequentialCuPlan | None:
    """Sequential copper samples of the curated database and the recovery rules (AC72).

    ``None`` when disabled, without a curation run or without samples: recoveries then follow
    the weathering zone.
    """
    s = settings.estimation.resource.sequential_cu
    database = _curated(settings) if s.enabled else None
    if database is None or not database.sequential_cu:
        return None
    traces = DesurveyHoles(curated_repository(settings)).execute(database).traces
    samples = locate_sequential_copper(database, traces)
    if len(samples.xyz) == 0:
        return None
    return SequentialCuPlan(
        samples, s.recovery(), s.radius_m, s.max_samples, s.min_samples, s.min_domain_samples
    )


def build_resource_report(settings: Settings) -> ReportResources:
    """Resource report from the graded block model."""
    e = settings.estimation
    out = estimation_dir(settings)
    params = replace(resource_params(settings), sequential=sequential_copper_plan(settings))
    return ReportResources(
        build_grade_store(settings),
        params,
        FileResourceWriter(
            out,
            out / "validation.json",
            e.ofr_file,
            model_validation_json=model_dir(settings) / "model_validation.json",
        ),
        MaxFlowClosureSolver(),
        constraints=build_pit_constraints(settings),
    )
