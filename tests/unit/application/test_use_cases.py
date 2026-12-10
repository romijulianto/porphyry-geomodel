"""ReviewQaqc, DesurveyHoles and CompositeAssays with fake ports (AC4, AC6)."""

import math
from dataclasses import replace

import numpy as np

from porphyry_geomodel.application.composite_assays import CompositeAssays
from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.application.settings import CompositeSettings
from porphyry_geomodel.domain.compositing import CompositingParams
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay, ValueFlag
from porphyry_geomodel.domain.qaqc import QcStatus
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType
from tests.unit.application.fakes import (
    FakeRepository,
    RecordingRenderer,
    RecordingStore,
    clean_database,
)


def _qc_database(biased_batch: str | None = None, contaminate: bool = False) -> DrillholeDatabase:
    base = clean_database(2)
    crm = Crm("CRM-A", 1.0, 0.02, 0.5, 0.02)
    qc: list[QcSample] = []
    rng = np.random.default_rng(3)
    for b in range(1, 41):
        batch = f"B{b:04d}"
        bias = 0.10 if batch == biased_batch else 0.0
        qc.append(
            QcSample(
                sample_id=f"C{b}",
                batch_id=batch,
                qc_type=QcType.CRM,
                crm_id="CRM-A",
                cu_pct=1.0 * (1 + bias) + rng.normal(0, 0.008),
                au_ppm=0.5 + rng.normal(0, 0.008),
            )
        )
        dirty = contaminate and b == 7
        qc.append(
            QcSample(
                sample_id=f"K{b}",
                batch_id=batch,
                qc_type=QcType.BLANK,
                cu_pct=0.05 if dirty else 0.0012,
                au_ppm=0.005,
                preceding_sample_id=base.assays[3].sample_id,
            )
        )
        qc.append(
            QcSample(
                sample_id=f"D{b}",
                batch_id=batch,
                qc_type=QcType.DUPLICATE,
                parent_sample_id=base.assays[b % 10].sample_id,
                cu_pct=base.assays[b % 10].cu_pct * 1.02,
                au_ppm=base.assays[b % 10].au_ppm * 0.97,
            )
        )
    return replace(base, qc_samples=tuple(qc), crms=(crm,))


def test_biased_crm_batch_is_flagged() -> None:
    renderer = RecordingRenderer()
    review = ReviewQaqc(FakeRepository(_qc_database(biased_batch="B0020")), renderer).execute()
    assert review.flagged_batches == ("B0020",)
    flagged = [r for r in review.crm_results if r.batch_id == "B0020" and r.element == "cu_pct"]
    assert flagged[0].status is QcStatus.FAILURE
    assert flagged[0].z > 3
    assert review.batch_mean_z["cu_pct"]["B0020"] > 3
    assert renderer.reviews == [review]


def test_clean_qc_flags_nothing() -> None:
    review = ReviewQaqc(FakeRepository(_qc_database()), RecordingRenderer()).execute()
    assert review.flagged_batches == ()
    assert review.contaminated_blanks == ()


def test_blank_contamination_after_high_grade_sample_is_flagged() -> None:
    review = ReviewQaqc(
        FakeRepository(_qc_database(contaminate=True)), RecordingRenderer()
    ).execute()
    assert review.contaminated_blanks == ("K7",)
    (blank,) = [b for b in review.blank_results if b.exceeds]
    assert blank.preceding_grade is not None
    assert blank.measured > blank.limit


def test_duplicate_precision_summary() -> None:
    review = ReviewQaqc(FakeRepository(_qc_database()), RecordingRenderer()).execute()
    assert review.duplicate_pairs
    assert review.duplicate_pass_fraction["cu_pct"] == 1.0
    assert review.hard_p90["cu_pct"] < 0.02


def test_desurvey_holes_reports_missing_survey_and_duplicate_collar() -> None:
    base = clean_database(4)
    db = replace(
        base,
        surveys=tuple(s for s in base.surveys if s.hole_id != "H01"),
        collars=(*base.collars, base.collars[2]),
    )
    result = DesurveyHoles(FakeRepository(db)).execute()
    assert set(result.traces) == {"H00", "H03"}
    assert result.rejected == {"H01": "missing survey", "H02": "duplicate collar record"}


def test_composite_use_case_conserves_metal_and_locates_composites() -> None:
    store = RecordingStore()
    settings = CompositeSettings(compositing=CompositingParams(length_m=4.0), cap_min_count=1000)
    result = CompositeAssays(FakeRepository(clean_database(3)), store, settings).execute()
    assert store.saved[0][0] is result
    assert not result.rejected
    before = sum(a.cu_pct * a.length for a in clean_database(3).assays)
    after = sum(c.cu_pct * c.cu_length for c in result.composites if c.cu_pct is not None)
    assert math.isclose(before, after, rel_tol=1e-12)
    assert all(not math.isnan(c.x) for c in result.composites)
    z0 = result.composites[0].z  # first composite of a -60 degree hole is below the collar
    assert z0 < clean_database(3).collars[0].z


def test_composite_use_case_skips_invalid_holes_and_applies_bdl_and_cap() -> None:
    base = clean_database(3)
    assays = list(base.assays)
    bad = assays[0]
    assays[0] = replace(bad, to_m=bad.to_m + 1.0)  # overlaps the next sample in H00
    i = next(k for k, a in enumerate(assays) if a.hole_id == "H01" and a.from_m == 0.0)
    assays[i] = Assay(
        "H01", 0.0, 2.0, "BDL", 0.001, 0.005, "B0001", ValueFlag.BELOW_DETECTION, ValueFlag.OK
    )
    j = next(k for k, a in enumerate(assays) if a.hole_id == "H02" and a.from_m == 4.0)
    assays[j] = replace(assays[j], cu_pct=25.0)
    db = replace(base, assays=tuple(assays))
    store = RecordingStore()
    settings = CompositeSettings(
        compositing=CompositingParams(length_m=2.0), cap_cu_percentile=90.0, cap_min_count=5
    )
    result = CompositeAssays(FakeRepository(db), store, settings).execute()
    assert set(result.rejected) == {"H00"}
    bdl = next(c for c in result.composites if c.hole_id == "H01" and c.from_m == 0.0)
    assert bdl.cu_pct == 0.0005
    outlier = next(c for c in result.composites if c.hole_id == "H02" and c.from_m == 4.0)
    assert outlier.cu_pct == 25.0
    assert outlier.cu_capped_pct is not None
    assert outlier.cu_capped_pct < 25.0
