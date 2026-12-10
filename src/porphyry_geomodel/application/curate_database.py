"""Use case: curate the validated database into the dataset used for modelling."""

from dataclasses import dataclass
from typing import Protocol

from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.application.results import ValidationReport
from porphyry_geomodel.application.validate_database import ValidateDatabase
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.domain.curation import (
    CurationParams,
    CurationResult,
    Terrain,
    curate_database,
)
from porphyry_geomodel.domain.database import DrillholeDatabase


class CurationStore(Protocol):
    """Persists the curated tables, the curation log and its report."""

    def save(self, result: CurationResult, residual: ValidationReport) -> None:
        """Write the curated dataset and the documentation of what was changed."""
        ...


class CuratedRepository:
    """A ``DrillholeRepository`` that serves the curated view of another repository.

    Every use case that must work on trustworthy data (compositing, modelling) takes this
    repository instead of the raw one, so the repairs are applied in exactly one place.
    """

    def __init__(
        self, inner: DrillholeRepository, params: CurationParams, terrain: Terrain | None = None
    ) -> None:
        """Wrap a raw repository; ``terrain`` is the DTM for the collar elevation check."""
        self._inner = inner
        self._params = params
        self._terrain = terrain

    def load(self) -> DrillholeDatabase:
        """The curated database."""
        return curate_database(self._inner.load(), self._params, self._terrain).database


@dataclass(frozen=True)
class CurationSummary:
    """The curation result together with what a validator still finds afterwards."""

    result: CurationResult
    residual: ValidationReport

    @property
    def residual_errors(self) -> int:
        """Errors left in the curated database (must be zero)."""
        return self.residual.error_count


class _Memory:
    def __init__(self, database: DrillholeDatabase) -> None:
        self._db = database

    def load(self) -> DrillholeDatabase:
        return self._db


class _Discard:
    def write(self, report: ValidationReport) -> None:
        return None


class CurateDatabase:
    """Apply the curation rules, re-validate the result and persist the dataset and its log."""

    def __init__(
        self,
        repository: DrillholeRepository,
        store: CurationStore,
        params: CurationParams,
        terrain: Terrain | None = None,
    ) -> None:
        """Wire the raw repository, the store, the rule thresholds and the DTM."""
        self._repository = repository
        self._store = store
        self._params = params
        self._terrain = terrain

    def execute(self) -> CurationSummary:
        """Curate, validate the curated database again and save everything."""
        result = curate_database(self._repository.load(), self._params, self._terrain)
        residual = ValidateDatabase(
            _Memory(result.database),
            _Discard(),
            default_rules(self._terrain, self._params.elevation_threshold_m),
        ).execute()
        self._store.save(result, residual)
        return CurationSummary(result, residual)
