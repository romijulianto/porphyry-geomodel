"""Ports of the estimation use cases."""

from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import (
    DuplicatePairs,
    EdaResult,
    EstimationOutput,
    EstimationRequest,
    EstimationResult,
    FittedVariogram,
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

    def save(self, model: BlockModel) -> None:
        """Persist the model with its ``extra`` columns."""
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
