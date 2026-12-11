"""Integrity rules of the normalised assay store (spec 005 workstream D, AC97g)."""

from porphyry_geomodel.application.validation.store_rules import (
    CheckWithoutOriginalRule,
    DispatchWithoutSampleRule,
    ResultUnitMismatchRule,
    ResultWithoutDispatchRule,
)
from porphyry_geomodel.domain.assay_store import AnalysisResult, Dispatch, ResultType, Sample
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.domain.validation import DefectType


def _result(
    rid: str,
    sample: str = "S1",
    *,
    element: str = "cu",
    unit: str | None = None,
    kind: ResultType = ResultType.ORIGINAL,
    batch: str = "B1",
) -> AnalysisResult:
    return AnalysisResult(
        rid,
        sample,
        element,
        0.5,
        ValueFlag.OK,
        unit or ("pct" if element == "cu" else "ppm"),
        0.001,
        "4A-ICP",
        batch,
        "LFN-1",
        kind,
    )


def _db(
    results: list[AnalysisResult], dispatches: list[Dispatch] | None = None
) -> DrillholeDatabase:
    return DrillholeDatabase(
        (),
        (),
        (),
        (),
        samples=(Sample("H1", 0.0, 2.0, "S1"),),
        dispatches=tuple(dispatches or [Dispatch("S1", "B1", "LFN", "FA30", None)]),
        results=tuple(results),
    )


def test_a_consistent_store_raises_nothing() -> None:
    results = [
        _result("R1"),
        _result("R2", element="au"),
        _result("R3", kind=ResultType.REASSAY, batch="R1"),
    ]
    db = _db(results, [Dispatch("S1", "B1", "LFN", "m"), Dispatch("S1", "R1", "LFN", "m")])
    for rule in (
        ResultWithoutDispatchRule(),
        DispatchWithoutSampleRule(),
        ResultUnitMismatchRule(),
        CheckWithoutOriginalRule(),
    ):
        assert rule.check(db) == []


def test_a_database_without_a_store_raises_nothing() -> None:
    empty = DrillholeDatabase((), (), (), ())
    assert ResultWithoutDispatchRule().check(empty) == []
    assert CheckWithoutOriginalRule().check(empty) == []


def test_a_result_in_a_batch_the_sample_was_never_sent_to_is_reported() -> None:
    issues = ResultWithoutDispatchRule().check(_db([_result("R1", batch="B9")]))
    assert [(i.defect_type, i.key) for i in issues] == [(DefectType.RESULT_WITHOUT_DISPATCH, "R1")]
    assert issues[0].hole_id == "H1"


def test_a_dispatch_of_an_unknown_sample_is_reported() -> None:
    db = _db([_result("R1")], [Dispatch("S1", "B1", "LFN", "m"), Dispatch("S7", "B1", "LFN", "m")])
    issues = DispatchWithoutSampleRule().check(db)
    assert [(i.defect_type, i.key) for i in issues] == [
        (DefectType.DISPATCH_WITHOUT_SAMPLE, "S7:B1")
    ]


def test_an_unknown_element_or_a_wrong_unit_is_reported() -> None:
    db = _db([_result("R1", unit="ppm"), _result("R2", element="mo"), _result("R3", element="au")])
    keys = {i.key for i in ResultUnitMismatchRule().check(db)}
    assert keys == {"R1", "R2"}


def test_a_reassay_or_umpire_without_an_original_is_reported() -> None:
    db = _db(
        [
            _result("R1", "S1", kind=ResultType.ORIGINAL),
            _result("R2", "S1", element="au", kind=ResultType.REASSAY, batch="B1"),
            _result("R3", "S1", kind=ResultType.UMPIRE),
        ]
    )
    issues = CheckWithoutOriginalRule().check(db)
    assert {i.key for i in issues} == {"R2"}
    assert issues[0].defect_type is DefectType.CHECK_WITHOUT_ORIGINAL
