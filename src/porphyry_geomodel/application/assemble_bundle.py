"""Use case: gather curated drillholes, model surfaces and the block model into one bundle."""

from pathlib import Path
from typing import Protocol

from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import InteropBundle, sample_trace
from porphyry_geomodel.domain.mesh import SurfaceMesh


class ModelArtifacts(Protocol):
    """Reads back what the model steps wrote (block model and surfaces)."""

    def load(self) -> tuple[BlockModel | None, tuple[SurfaceMesh, ...]]:
        """Return the block model (if built) and the surfaces."""
        ...

    @property
    def directory(self) -> Path:
        """Where the artefacts live (for messages)."""
        ...


class AssembleBundle:
    """Bundle of the curated database, desurveyed traces, surfaces and block model."""

    def __init__(
        self,
        repository: DrillholeRepository,
        artifacts: ModelArtifacts,
        project: str = "bukit-hijau",
        trace_step_m: float = 10.0,
    ) -> None:
        """Wire the (curated) repository and the model artefacts."""
        self._repository = repository
        self._artifacts = artifacts
        self._project = project
        self._step = trace_step_m

    def execute(self) -> InteropBundle:
        """Assemble the bundle; traces are polylines every ``trace_step_m`` metres."""
        db = self._repository.load()
        traces = DesurveyHoles(self._repository).execute(db).traces
        depth = {c.hole_id: c.max_depth for c in db.collars}
        sampled = tuple(sample_trace(h, t, depth[h], self._step) for h, t in sorted(traces.items()))
        blocks, surfaces = self._artifacts.load()
        return InteropBundle(db, sampled, surfaces, blocks, self._project)
