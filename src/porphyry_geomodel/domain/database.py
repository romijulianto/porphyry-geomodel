"""The unvalidated drillhole database as loaded from a repository."""

from dataclasses import dataclass

from porphyry_geomodel.domain.assay_store import AnalysisResult, Dispatch, Sample
from porphyry_geomodel.domain.core_records import (
    AlterationInterval,
    CoreRun,
    DensityMeasurement,
    MultiElement,
    SequentialCopper,
)
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Drillhole,
    DrillholeIntegrityError,
    LithologyInterval,
    SurveyStation,
)
from porphyry_geomodel.domain.qc_records import Crm, QcSample


@dataclass(frozen=True)
class DrillholeDatabase:
    """Flat record collections exactly as read; no integrity is assumed."""

    collars: tuple[Collar, ...]
    surveys: tuple[SurveyStation, ...]
    assays: tuple[Assay, ...]
    lithologies: tuple[LithologyInterval, ...]
    qc_samples: tuple[QcSample, ...] = ()
    crms: tuple[Crm, ...] = ()
    alterations: tuple[AlterationInterval, ...] = ()
    core_runs: tuple[CoreRun, ...] = ()
    densities: tuple[DensityMeasurement, ...] = ()
    sequential_cu: tuple[SequentialCopper, ...] = ()
    multi_element: tuple[MultiElement, ...] = ()
    # The normalised assay store (ADR-0033). ``assays`` stays the flat one-row-per-sample view that
    # compositing reads: the original results as delivered in a raw database, the best values in a
    # curated one. Empty for a database loaded from the flat layout.
    samples: tuple[Sample, ...] = ()
    dispatches: tuple[Dispatch, ...] = ()
    results: tuple[AnalysisResult, ...] = ()

    def build_drillholes(self) -> tuple[list[Drillhole], dict[str, str]]:
        """Assemble aggregates; holes that violate integrity are rejected with the reason.

        Returns the valid drillholes and a mapping ``hole_id -> reason`` for the rejected ones.
        A hole id that appears in more than one collar record is rejected as ambiguous.
        """
        collar_count: dict[str, int] = {}
        for c in self.collars:
            collar_count[c.hole_id] = collar_count.get(c.hole_id, 0) + 1
        surveys = _group(self.surveys)
        assays = _group(self.assays)
        liths = _group(self.lithologies)
        holes: list[Drillhole] = []
        rejected: dict[str, str] = {}
        seen: set[str] = set()
        for collar in self.collars:
            if collar.hole_id in seen:
                continue
            seen.add(collar.hole_id)
            if collar_count[collar.hole_id] > 1:
                rejected[collar.hole_id] = "duplicate collar record"
                continue
            try:
                holes.append(
                    Drillhole.create(
                        collar,
                        surveys.get(collar.hole_id, []),
                        assays.get(collar.hole_id, []),
                        liths.get(collar.hole_id, []),
                    )
                )
            except DrillholeIntegrityError as exc:
                rejected[collar.hole_id] = str(exc)
        return holes, rejected


def _group[T: (SurveyStation, Assay, LithologyInterval)](
    records: tuple[T, ...],
) -> dict[str, list[T]]:
    grouped: dict[str, list[T]] = {}
    for r in records:
        grouped.setdefault(r.hole_id, []).append(r)
    return grouped
