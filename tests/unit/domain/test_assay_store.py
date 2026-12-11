"""The best-value rule of the normalised assay store (spec 005 workstream D, AC97 and AC98)."""

from datetime import date

import pytest

from porphyry_geomodel.domain.assay_store import (
    PRIORITY_RULE,
    AnalysisResult,
    ResultType,
    best_values,
    result_is_usable,
)
from porphyry_geomodel.domain.drillhole import ValueFlag


def _r(
    rid: str,
    kind: ResultType,
    value: float | None,
    *,
    sample: str = "S1",
    element: str = "cu",
    flag: ValueFlag = ValueFlag.OK,
    reported: date | None = date(2026, 1, 10),
) -> AnalysisResult:
    return AnalysisResult(
        result_id=rid,
        sample_id=sample,
        element=element,
        value=value,
        flag=flag,
        unit="pct",
        detection_limit=0.001,
        method="4A-ICP",
        batch_id="B1",
        certificate_no="LFN-2026-0001",
        result_type=kind,
        received_on=date(2026, 1, 1),
        reported_on=reported,
    )


def _only(results: list[AnalysisResult]):  # type: ignore[no-untyped-def]
    (best,) = best_values(results)
    return best


def test_the_original_is_used_when_there_is_nothing_else() -> None:
    best = _only([_r("R1", ResultType.ORIGINAL, 0.50)])
    assert (best.value, best.result_id, best.result_type) == (0.50, "R1", ResultType.ORIGINAL)
    assert best.rule == "original"


def test_an_accepted_reassay_beats_the_original() -> None:
    best = _only([_r("R1", ResultType.ORIGINAL, 0.50), _r("R2", ResultType.REASSAY, 0.46)])
    assert (best.value, best.result_id, best.result_type) == (0.46, "R2", ResultType.REASSAY)
    assert best.rule == "accepted_reassay"


def test_the_latest_reported_reassay_wins() -> None:
    best = _only(
        [
            _r("R1", ResultType.ORIGINAL, 0.50),
            _r("R2", ResultType.REASSAY, 0.46, reported=date(2026, 2, 1)),
            _r("R3", ResultType.REASSAY, 0.47, reported=date(2026, 3, 1)),
        ]
    )
    assert best.result_id == "R3"


def test_an_umpire_or_duplicate_result_is_never_chosen() -> None:
    best = _only(
        [
            _r("R1", ResultType.ORIGINAL, 0.50),
            _r("R2", ResultType.UMPIRE, 0.60, reported=date(2026, 9, 1)),
            _r("R3", ResultType.DUPLICATE, 0.40, reported=date(2026, 9, 2)),
        ]
    )
    assert (best.value, best.result_id) == (0.50, "R1")


def test_an_umpire_does_not_replace_an_original_even_when_the_original_is_missing() -> None:
    best = _only(
        [
            _r("R1", ResultType.ORIGINAL, None, flag=ValueFlag.MISSING),
            _r("R2", ResultType.UMPIRE, 0.60),
        ]
    )
    assert best.value is None
    assert best.flag is ValueFlag.MISSING
    assert best.rule == "no_usable_result"


@pytest.mark.parametrize(
    "flag", [ValueFlag.QUARANTINED, ValueFlag.SENTINEL, ValueFlag.MISSING]
)
def test_an_unusable_reassay_does_not_replace_a_good_original(flag: ValueFlag) -> None:
    best = _only(
        [_r("R1", ResultType.ORIGINAL, 0.50), _r("R2", ResultType.REASSAY, None, flag=flag)]
    )
    assert (best.value, best.result_id) == (0.50, "R1")


def test_a_quarantined_original_without_a_reassay_stays_out_with_its_flag() -> None:
    best = _only([_r("R1", ResultType.ORIGINAL, None, flag=ValueFlag.QUARANTINED)])
    assert best.value is None
    assert best.flag is ValueFlag.QUARANTINED
    assert best.result_id == "R1"


def test_a_quarantined_original_is_replaced_by_its_accepted_reassay() -> None:
    best = _only(
        [
            _r("R1", ResultType.ORIGINAL, None, flag=ValueFlag.QUARANTINED),
            _r("R2", ResultType.REASSAY, 0.44),
        ]
    )
    assert (best.value, best.flag, best.result_id) == (0.44, ValueFlag.OK, "R2")


def test_a_below_detection_reassay_is_usable_and_keeps_its_flag() -> None:
    best = _only(
        [
            _r("R1", ResultType.ORIGINAL, 0.003),
            _r("R2", ResultType.REASSAY, 0.0005, flag=ValueFlag.BELOW_DETECTION),
        ]
    )
    assert (best.value, best.flag) == (0.0005, ValueFlag.BELOW_DETECTION)


def test_each_sample_and_element_gets_its_own_best_value_in_a_stable_order() -> None:
    results = [
        _r("R4", ResultType.ORIGINAL, 0.3, sample="S2", element="au"),
        _r("R1", ResultType.ORIGINAL, 0.5, sample="S1", element="cu"),
        _r("R2", ResultType.REASSAY, 0.45, sample="S1", element="cu"),
        _r("R3", ResultType.ORIGINAL, 0.2, sample="S1", element="au"),
    ]
    got = [(b.sample_id, b.element, b.result_id) for b in best_values(results)]
    assert got == [("S1", "au", "R3"), ("S1", "cu", "R2"), ("S2", "au", "R4")]


def test_a_sample_with_only_an_umpire_result_has_no_best_value_row() -> None:
    assert best_values([_r("R1", ResultType.UMPIRE, 0.5)]) == ()


def test_usable_means_a_number_with_an_ok_or_below_detection_flag() -> None:
    assert result_is_usable(_r("R1", ResultType.ORIGINAL, 0.1))
    assert result_is_usable(_r("R1", ResultType.ORIGINAL, 0.0005, flag=ValueFlag.BELOW_DETECTION))
    assert not result_is_usable(_r("R1", ResultType.ORIGINAL, None, flag=ValueFlag.MISSING))
    assert not result_is_usable(_r("R1", ResultType.ORIGINAL, 0.1, flag=ValueFlag.QUARANTINED))
    assert not result_is_usable(_r("R1", ResultType.ORIGINAL, None))


def test_the_priority_rule_is_stated_in_words() -> None:
    text = " ".join(PRIORITY_RULE).lower()
    for word in ("re-assay", "original", "umpire", "quarantined"):
        assert word in text
