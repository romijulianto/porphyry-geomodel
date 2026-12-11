"""The umpire section of the QA/QC review (spec 005 workstream D, AC98)."""

from datetime import date

import numpy as np
import pytest

from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.domain.assay_store import AnalysisResult, Dispatch, ResultType, Sample
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay, Collar, SurveyStation, ValueFlag
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType
from porphyry_geomodel.domain.umpire import UmpireLimits
from tests.unit.application.fakes import FakeRepository, RecordingRenderer

CRMS = (Crm("CRM-L", 0.25, 0.006, 0.25, 0.012),)


def _result(rid: str, sample: str, element: str, value: float, kind: ResultType, batch: str):  # type: ignore[no-untyped-def]
    return AnalysisResult(
        rid,
        sample,
        element,
        value,
        ValueFlag.OK,
        "pct" if element == "cu" else "ppm",
        0.001 if element == "cu" else 0.005,
        "m",
        batch,
        "C",
        kind,
        date(2025, 1, 1),
        date(2025, 2, 1),
    )


def _database(
    *, cu_bias: float, n: int = 120, failed_batch: bool = False, seed: int = 3
) -> DrillholeDatabase:
    """``n`` samples in batch B1 (and, if asked, a failed batch B2) with an umpire result each."""
    rng = np.random.default_rng(seed)
    assays, samples, dispatches, results, qc = [], [], [], [], []
    grades = np.exp(rng.normal(np.log(0.4), 0.8, 2 * n))
    k = 0
    for batch, count in (("B1", n), ("B2", n if failed_batch else 0)):
        for _ in range(count):
            sid = f"S{k:04d}"
            cu, au = float(grades[k]), float(grades[k]) * 0.7
            factor = 1.2 if batch == "B2" else 1.0
            assays.append(Assay("H1", 2.0 * k, 2.0 * k + 2.0, sid, cu * factor, au, batch))
            samples.append(Sample("H1", 2.0 * k, 2.0 * k + 2.0, sid))
            dispatches += [
                Dispatch(sid, batch, "LFN", "m"),
                Dispatch(sid, "U1", "UMP", "m"),
            ]
            results += [
                _result(f"O{2 * k}", sid, "cu", cu * factor, ResultType.ORIGINAL, batch),
                _result(f"O{2 * k + 1}", sid, "au", au, ResultType.ORIGINAL, batch),
                _result(
                    f"U{2 * k}",
                    sid,
                    "cu",
                    cu * (1 + cu_bias) * float(np.exp(rng.normal(0, 0.03))),
                    ResultType.UMPIRE,
                    "U1",
                ),
                _result(
                    f"U{2 * k + 1}",
                    sid,
                    "au",
                    au * float(np.exp(rng.normal(0, 0.03))),
                    ResultType.UMPIRE,
                    "U1",
                ),
            ]
            k += 1
    for b, factor in (("B1", 1.0), ("B2", 1.2 if failed_batch else 1.0)):
        qc += [
            QcSample(
                sample_id=f"Q{b}{j}",
                batch_id=b,
                qc_type=QcType.CRM,
                cu_pct=0.25 * factor,
                au_ppm=0.25 * factor,
                crm_id="CRM-L",
            )
            for j in range(2)
        ]
    return DrillholeDatabase(
        (Collar("H1", 0.0, 0.0, 1400.0, 2.0 * k),),
        (SurveyStation("H1", 0.0, 0.0, -90.0),),
        tuple(assays),
        (),
        tuple(qc),
        CRMS,
        samples=tuple(samples),
        dispatches=tuple(dispatches),
        results=tuple(results),
    )


def _review(db: DrillholeDatabase, thresholds: QaqcThresholds | None = None):  # type: ignore[no-untyped-def]
    return ReviewQaqc(FakeRepository(db), RecordingRenderer(), thresholds).execute()


def test_the_review_pairs_every_umpire_result_with_its_original() -> None:
    umpire = _review(_database(cu_bias=0.04)).umpire
    assert umpire is not None
    by_element = {s.element: s for s in umpire.statistics}
    assert set(by_element) == {"cu_pct", "au_ppm"}
    assert by_element["cu_pct"].n_pairs == 120
    assert umpire.n_samples == 120
    assert umpire.laboratory == "UMP"
    assert len(umpire.pairs["cu_pct"]) == 120


def test_the_known_bias_is_recovered_and_judged_against_the_limits() -> None:
    umpire = _review(_database(cu_bias=0.03)).umpire
    assert umpire is not None
    cu = {s.element: s for s in umpire.statistics}["cu_pct"]
    assert cu.bias_pct == pytest.approx(3.0, abs=1.0)
    assert cu.bias_ci_pct[0] < cu.bias_pct < cu.bias_ci_pct[1]
    assert "bias" not in cu.failures  # 3 % is inside the 5 % limit
    assert "hard" not in cu.failures
    au = {s.element: s for s in umpire.statistics}["au_ppm"]
    assert abs(au.bias_pct) < 2.0


def test_an_unbiased_umpire_passes() -> None:
    umpire = _review(_database(cu_bias=0.0)).umpire
    assert umpire is not None
    assert all(s.passed for s in umpire.statistics)


def test_a_biased_umpire_fails_and_the_limits_are_configurable() -> None:
    biased = _review(_database(cu_bias=0.12)).umpire
    assert biased is not None
    assert not {s.element: s for s in biased.statistics}["cu_pct"].passed
    loose = QaqcThresholds(umpire=UmpireLimits(bias_pct_max=15.0, slope_tolerance=0.2))
    relaxed = _review(_database(cu_bias=0.12), loose).umpire
    assert relaxed is not None
    assert {s.element: s for s in relaxed.statistics}["cu_pct"].passed


def test_originals_of_a_failed_batch_are_not_compared_with_the_umpire() -> None:
    umpire = _review(_database(cu_bias=0.0, failed_batch=True)).umpire
    assert umpire is not None
    assert umpire.n_failed_batch_excluded == 120
    assert {s.element: s for s in umpire.statistics}["cu_pct"].n_pairs == 120  # only B1


def test_a_database_without_umpire_results_has_no_umpire_review() -> None:
    db = _database(cu_bias=0.0)
    flat = DrillholeDatabase(db.collars, db.surveys, db.assays, (), db.qc_samples, db.crms)
    assert _review(flat).umpire is None
