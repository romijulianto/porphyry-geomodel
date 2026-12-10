"""Ports of the estimation use cases."""

from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    ContactResult,
    DuplicatePairs,
    EdaResult,
    EstimationOutput,
    EstimationRequest,
    EstimationResult,
    FittedVariogram,
    HaloResult,
    KnaResult,
    NeighbourhoodMetrics,
    OrientationResult,
    ResourceResult,
    ValidationResult,
    VariogramRequest,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.composite import Composite


class CompositeLoader(Protocol):
    """Reads the located composites written by the compositing step."""

    def load(self) -> list[Composite]:
        """All composites (with positions and capped grades)."""
        ...


class DuplicateSource(Protocol):
    """Field duplicates with their parents (for the measurement-error part of the nugget)."""

    def load(self) -> DuplicatePairs:
        """Every duplicate pair."""
        ...


class NeighbourhoodProbe(Protocol):
    """Kriging-neighbourhood metrics of test blocks."""

    def evaluate(self, request: EstimationRequest) -> NeighbourhoodMetrics:
        """Slope, kriging efficiency, weight of the mean and negative weights per block."""
        ...


class KnaWriter(Protocol):
    """Persists the kriging neighbourhood analysis."""

    def write(self, result: KnaResult) -> None:
        """Write the table, the figure and the report."""
        ...


class ContactWriter(Protocol):
    """Persists the contact analysis."""

    def write(self, result: ContactResult) -> None:
        """Write the profile table, the figure and the decision."""
        ...


class DistanceTransform(Protocol):
    """Euclidean distance from every cell of a regular grid to the nearest masked cell."""

    def distance(
        self, mask: NDArray[np.bool_], spacing: tuple[float, float, float]
    ) -> NDArray[np.float64]:
        """Distances (same shape as ``mask``, 0 inside it); ``spacing`` per axis of ``mask``."""
        ...


class OrientationWriter(Protocol):
    """Persists the orientation test."""

    def write(self, result: OrientationResult) -> None:
        """Write the comparison table and the choices."""
        ...


class HaloWriter(Protocol):
    """Persists the proximal-halo analysis."""

    def write(self, result: HaloResult) -> None:
        """Write the profile, the trends and the decision."""
        ...


class ClosureSolver(Protocol):
    """Maximum-value closure of blocks under precedence arcs (the ultimate pit)."""

    def solve(
        self, values: NDArray[np.float64], arcs: tuple[NDArray[np.int64], NDArray[np.int64]]
    ) -> NDArray[np.bool_]:
        """Blocks of the closure; ``arcs`` are (block, block that must be mined before it)."""
        ...


class VariogramFitter(Protocol):
    """Experimental variograms in three directions and a fitted nested model."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        """Fit one domain and element."""
        ...


class GradeEstimator(Protocol):
    """Estimates block grades of one domain and element."""

    name: str

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        """Estimates for ``request.centroids``."""
        ...


class BlockGradeStore(Protocol):
    """Reads the coded block model and writes it back with grade attributes."""

    def load(self) -> BlockModel:
        """The block model of the model step."""
        ...

    def save(self, model: BlockModel, notes: dict[str, object] | None = None) -> None:
        """Persist the block model with its grade columns (``notes`` go to the metadata)."""
        ...


class TruthSource(Protocol):
    """The true grade field (synthetic data only): used to measure, never to estimate."""

    def at(
        self, xyz: NDArray[np.float64]
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], float]:
        """True Cu %, Au g/t at the points (``nan`` outside) and the largest centre offset in m."""
        ...


class EdaWriter(Protocol):
    """Persists the domain statistics."""

    def write(self, eda: EdaResult) -> None:
        """Write tables and charts."""
        ...


class VariogramStore(Protocol):
    """Persists fitted variograms (JSON and plots)."""

    def save(self, fits: dict[tuple[str, str], FittedVariogram]) -> None:
        """Write one JSON per model, a summary table and the plots."""
        ...


class ValidationWriter(Protocol):
    """Persists the validation tables and figures."""

    def write(
        self,
        validation: ValidationResult,
        eda: EdaResult,
        blocks: BlockModel,
        estimation: EstimationResult,
    ) -> None:
        """Write the validation report, swaths and visual checks."""
        ...


class ResourceWriter(Protocol):
    """Persists the resource report."""

    def write(self, resource: ResourceResult) -> None:
        """Write the Markdown report, CSV tables and charts."""
        ...
