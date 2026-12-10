"""Hand-made fakes of the application ports and a small clean database builder."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from porphyry_geomodel.application.results import CompositeResult, QaqcReview, ValidationReport
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    LithologyInterval,
    SurveyStation,
)
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType


@dataclass
class FakeRepository:
    database: DrillholeDatabase

    def load(self) -> DrillholeDatabase:
        return self.database


@dataclass
class RecordingWriter:
    reports: list[ValidationReport] = field(default_factory=list)

    def write(self, report: ValidationReport) -> None:
        self.reports.append(report)


@dataclass
class RecordingRenderer:
    reviews: list[QaqcReview] = field(default_factory=list)

    def render(self, review: QaqcReview) -> None:
        self.reviews.append(review)


@dataclass
class RecordingStore:
    saved: list[tuple[CompositeResult, Sequence[Composite]]] = field(default_factory=list)

    def save(self, result: CompositeResult, composites: Sequence[Composite]) -> None:
        self.saved.append((result, composites))


def clean_hole(hole_id: str, x: float = 0.0, y: float = 0.0, z: float = 1400.0, n: int = 10):
    """Return (collar, surveys, assays, lithologies) of a 20 m hole in two lithologies."""
    depth = 2.0 * n
    collar = Collar(hole_id, x, y, z, depth)
    surveys = [SurveyStation(hole_id, 0.0, 45.0, -60.0), SurveyStation(hole_id, 10.0, 45.5, -59.5)]
    assays = [
        Assay(
            hole_id,
            2.0 * i,
            2.0 * i + 2.0,
            f"{hole_id}-{i:02d}",
            0.2 + 0.05 * i,
            0.1 + 0.02 * i,
            "B0001",
        )
        for i in range(n)
    ]
    liths = [
        LithologyInterval(hole_id, 0.0, 9.0, "AND", "HYP"),
        LithologyInterval(hole_id, 9.0, depth, "POR", "HYP"),
    ]
    return collar, surveys, assays, liths


def clean_database(n_holes: int = 12) -> DrillholeDatabase:
    """A defect-free database on a gently sloping plane, with QC inserts."""
    collars, surveys, assays, liths = [], [], [], []
    for k in range(n_holes):
        c, s, a, li = clean_hole(
            f"H{k:02d}", x=80.0 * (k % 4), y=80.0 * (k // 4), z=1400 + 0.03 * 80.0 * (k % 4)
        )
        collars.append(c)
        surveys += s
        assays += a
        liths += li
    crms = (Crm("CRM-A", 1.0, 0.02, 0.5, 0.02),)
    qc = tuple(
        QcSample(
            sample_id=f"Q{i}",
            batch_id=f"B{i:04d}",
            qc_type=QcType.CRM,
            crm_id="CRM-A",
            cu_pct=1.0 + 0.002 * (i % 3 - 1),
            au_ppm=0.5,
        )
        for i in range(6)
    )
    return DrillholeDatabase(tuple(collars), tuple(surveys), tuple(assays), tuple(liths), qc, crms)


def with_assay(db: DrillholeDatabase, index: int, **changes: object) -> DrillholeDatabase:
    """Copy of the database with one assay modified."""
    assays = list(db.assays)
    assays[index] = replace(assays[index], **changes)  # type: ignore[arg-type]
    return replace(db, assays=tuple(assays))
