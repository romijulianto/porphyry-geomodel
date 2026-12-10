"""Use case: desurvey every hole of the database."""

from collections import Counter

from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.application.results import DesurveyResult
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import DesurveyedTrace, desurvey


class DesurveyHoles:
    """Minimum-curvature traces for all holes that have one collar and a survey."""

    def __init__(self, repository: DrillholeRepository) -> None:
        """Wire the repository."""
        self._repository = repository

    def execute(self, database: DrillholeDatabase | None = None) -> DesurveyResult:
        """Return the traces; holes without a usable collar or survey are listed as rejected."""
        db = database if database is not None else self._repository.load()
        surveys: dict[str, list[tuple[float, float, float]]] = {}
        for s in db.surveys:
            surveys.setdefault(s.hole_id, []).append((s.depth, s.azimuth, s.dip))
        collar_count = Counter(c.hole_id for c in db.collars)
        traces: dict[str, DesurveyedTrace] = {}
        rejected: dict[str, str] = {}
        for collar in db.collars:
            hole_id = collar.hole_id
            if hole_id in traces or hole_id in rejected:
                continue
            if collar_count[hole_id] > 1:
                rejected[hole_id] = "duplicate collar record"
                continue
            stations = sorted(surveys.get(hole_id, []))
            if not stations:
                rejected[hole_id] = "missing survey"
                continue
            depth, azimuth, dip = zip(*stations, strict=True)
            try:
                traces[hole_id] = desurvey((collar.x, collar.y, collar.z), depth, azimuth, dip)
            except ValueError as exc:
                rejected[hole_id] = str(exc)
        return DesurveyResult(traces=traces, rejected=rejected)
