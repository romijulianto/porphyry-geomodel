"""Curation of the normalised store: accepted re-assays supply the best value, nothing else moves."""

from dataclasses import replace
from datetime import date

import pytest

from porphyry_geomodel.domain.assay_store import (
    AnalysisResult,
    BestValue,
    Dispatch,
    ResultType,
    Sample,
)
from porphyry_geomodel.domain.curation import CurationParams, curate_database
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay, Collar, SurveyStation, ValueFlag
from porphyry_geomodel.domain.qaqc_actions import FailedBatchPolicy
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType
from porphyry_geomodel.domain.store_curation import summarise_changes

CRMS = (Crm("CRM-L", 0.25, 0.006, 0.25, 0.012),)
TRUE_CU = 0.40


def _crm(sid: str, batch: str, factor: float = 1.0) -> QcSample:
    return QcSample(
        sample_id=sid,
        batch_id=batch,
        qc_type=QcType.CRM,
        cu_pct=0.25 * factor,
        au_ppm=0.25 * factor,
        crm_id="CRM-L",
    )


def _result(
    rid: str, sample: str, element: str, value: float | None, kind: ResultType, batch: str
) -> AnalysisResult:
    return AnalysisResult(
        rid,
        sample,
        element,
        value,
        ValueFlag.OK if value is not None else ValueFlag.MISSING,
        "pct" if element == "cu" else "ppm",
        0.001 if element == "cu" else 0.005,
        "4A-ICP",
        batch,
        f"LFN-{batch}",
        kind,
        date(2025, 1, 1),
        date(2025, 2, 1) if kind is ResultType.ORIGINAL else date(2025, 4, 1),
    )


def _database(*, reassay_batch_factor: float = 1.0, n_reassayed: int = 6) -> DrillholeDatabase:
    """Four batches of six 2 m samples; B2 is biased (+15 %) and its samples are re-assayed."""
    assays, samples, dispatches, results, qc = [], [], [], [], []
    n = 0
    for b in range(1, 5):
        batch = f"B{b}"
        factor = 1.15 if batch == "B2" else 1.0
        for _ in range(6):
            sid = f"S{n:03d}"
            cu, au = TRUE_CU * factor, 0.30 * factor
            assays.append(
                Assay(
                    "H1",
                    2.0 * n,
                    2.0 * n + 2.0,
                    sid,
                    cu,
                    au,
                    batch,
                    lab_method="FA30 / 4A",
                    certificate_no=f"LFN-{batch}",
                    received_on=date(2025, 1, 1),
                    reported_on=date(2025, 2, 1),
                    cu_result_id=f"R{2 * n:05d}",
                    au_result_id=f"R{2 * n + 1:05d}",
                )
            )
            samples.append(Sample("H1", 2.0 * n, 2.0 * n + 2.0, sid))
            dispatches.append(Dispatch(sid, batch, "LFN", "FA30 / 4A", date(2024, 12, 29)))
            results += [
                _result(f"R{2 * n:05d}", sid, "cu", cu, ResultType.ORIGINAL, batch),
                _result(f"R{2 * n + 1:05d}", sid, "au", au, ResultType.ORIGINAL, batch),
            ]
            n += 1
        qc += [_crm(f"Q{b}{k}", batch, factor) for k in range(2)]
    # the re-assay of the first ``n_reassayed`` samples of B2, in batch R1 with its own CRMs
    for i, sid in enumerate(f"S{k:03d}" for k in range(6, 6 + n_reassayed)):
        dispatches.append(Dispatch(sid, "R1", "LFN", "FA30 / 4A", date(2025, 3, 1)))
        results += [
            _result(f"X{2 * i:05d}", sid, "cu", TRUE_CU * 1.01, ResultType.REASSAY, "R1"),
            _result(f"X{2 * i + 1:05d}", sid, "au", 0.30 * 1.01, ResultType.REASSAY, "R1"),
        ]
    qc += [_crm(f"QR{k}", "R1", reassay_batch_factor) for k in range(2)]
    # an umpire check of one sample of an accepted batch
    dispatches.append(Dispatch("S000", "U1", "UMP", "FA50", date(2025, 3, 1)))
    results.append(_result("U00001", "S000", "cu", 9.99, ResultType.UMPIRE, "U1"))
    collar = Collar("H1", 0.0, 0.0, 1400.0, 2.0 * n)
    return DrillholeDatabase(
        (collar,),
        (SurveyStation("H1", 0.0, 0.0, -90.0),),
        tuple(assays),
        (),
        tuple(qc),
        CRMS,
        samples=tuple(samples),
        dispatches=tuple(dispatches),
        results=tuple(results),
    )


def _without_store(db: DrillholeDatabase) -> DrillholeDatabase:
    return replace(db, samples=(), dispatches=(), results=())


def test_an_accepted_reassay_supplies_the_value_of_a_quarantined_sample() -> None:
    result = curate_database(_database(), CurationParams())
    by_id = {a.sample_id: a for a in result.database.assays}
    for i in range(6, 12):
        a = by_id[f"S{i:03d}"]
        assert (a.cu_pct, a.cu_flag, a.cu_source) == (pytest.approx(0.404), ValueFlag.OK, "reassay")
        assert (a.au_ppm, a.au_source) == (pytest.approx(0.303), "reassay")
        assert a.qc_status == "failed_batch"  # the origin stays on record


def test_samples_without_a_reassay_get_exactly_the_values_the_flat_curation_gave() -> None:
    db = _database()
    with_store = curate_database(db, CurationParams()).database.assays
    flat = curate_database(_without_store(db), CurationParams()).database.assays
    assert len(with_store) == len(flat)
    reassayed = {f"S{i:03d}" for i in range(6, 12)}
    for a, b in zip(with_store, flat, strict=True):
        assert a.sample_id == b.sample_id
        if a.sample_id in reassayed:
            continue
        assert (a.cu_pct, a.au_ppm, a.cu_flag, a.au_flag, a.qc_status) == (
            b.cu_pct,
            b.au_ppm,
            b.cu_flag,
            b.au_flag,
            b.qc_status,
        )
        assert (a.cu_source, a.au_source) == ("original", "original")


def test_the_umpire_result_never_replaces_an_original() -> None:
    result = curate_database(_database(), CurationParams())
    s0 = next(a for a in result.database.assays if a.sample_id == "S000")
    assert s0.cu_pct == TRUE_CU
    assert s0.cu_source == "original"
    best = {(b.sample_id, b.element): b for b in result.best_values}
    assert best[("S000", "cu")].result_type is ResultType.ORIGINAL
    assert all(b.result_type is not ResultType.UMPIRE for b in result.best_values)


def test_a_partly_reassayed_failed_batch_keeps_its_quarantine_for_the_rest() -> None:
    result = curate_database(_database(n_reassayed=4), CurationParams())
    by_id = {a.sample_id: a for a in result.database.assays}
    assert by_id["S006"].cu_source == "reassay"
    assert by_id["S010"].cu_flag is ValueFlag.QUARANTINED
    assert by_id["S010"].cu_pct is None
    rules = {a.rule for a in result.actions}
    assert "quarantine_failed_batch" in rules
    assert "failed_batch_reassayed" not in rules


def test_a_fully_reassayed_batch_closes_its_query() -> None:
    result = curate_database(_database(), CurationParams())
    assert "quarantine_failed_batch" not in {a.rule for a in result.actions}
    (query,) = [q for q in result.queries if q.rule == "failed_batch_reassayed"]
    assert (query.owner, query.status.value) == ("laboratory", "closed")


def test_a_reassay_batch_that_fails_its_own_crm_control_is_quarantined() -> None:
    result = curate_database(_database(reassay_batch_factor=1.15), CurationParams())
    by_id = {a.sample_id: a for a in result.database.assays}
    assert by_id["S006"].cu_flag is ValueFlag.QUARANTINED  # no accepted re-assay: stays out
    assert by_id["S006"].cu_source == "original"
    quarantined = [r for r in result.database.results if r.result_type is ResultType.REASSAY]
    assert {r.flag for r in quarantined} == {ValueFlag.QUARANTINED}
    assert {r.qc_status for r in quarantined} == {"failed_batch"}


def test_include_flagged_still_prefers_the_accepted_reassay() -> None:
    params = CurationParams(failed_batch_policy=FailedBatchPolicy.INCLUDE_FLAGGED)
    by_id = {a.sample_id: a for a in curate_database(_database(), params).database.assays}
    assert by_id["S006"].cu_source == "reassay"
    assert by_id["S006"].cu_pct == pytest.approx(0.404)


def test_the_effect_of_the_reassays_is_measured_against_the_value_as_reported() -> None:
    result = curate_database(_database(), CurationParams())
    changes = result.reassay_changes
    assert len(changes) == 12  # six samples, two elements
    cu = [c for c in changes if c.element == "cu"]
    assert all(c.original == pytest.approx(TRUE_CU * 1.15) for c in cu)  # not the quarantined None
    assert all(c.change_pct == pytest.approx(100 * (1.01 / 1.15 - 1)) for c in cu)
    summary = summarise_changes(changes)
    assert summary["samples"] == 6
    assert summary["cu_mean_pct"] == pytest.approx(100 * (1.01 / 1.15 - 1))
    assert summary["cu_n"] == 6


def test_the_curated_store_is_consistent_with_the_flat_assays() -> None:
    result = curate_database(_database(), CurationParams())
    db = result.database
    assert {s.sample_id for s in db.samples} == {a.sample_id for a in db.assays}
    keys = {(d.sample_id, d.batch_id) for d in db.dispatches}
    assert all((r.sample_id, r.batch_id) in keys for r in db.results)
    best = {(b.sample_id, b.element): b for b in result.best_values}
    for a in db.assays:
        assert best[(a.sample_id, "cu")].value == a.cu_pct
        assert best[(a.sample_id, "au")].value == a.au_ppm
    assert isinstance(next(iter(best.values())), BestValue)
