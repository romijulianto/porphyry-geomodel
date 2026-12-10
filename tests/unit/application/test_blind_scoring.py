"""Scoring of the validator against a blind defect manifest (AC62): recall per type and false positives."""

from porphyry_geomodel.application.score_blind_defects import InjectedDefect, score
from porphyry_geomodel.domain.validation import DefectType, Severity, ValidationIssue


def _issue(kind: DefectType, hole: str, key: str) -> ValidationIssue:
    return ValidationIssue(kind, Severity.WARNING, "assay", hole, key, "m")


def test_a_defect_is_detected_by_any_issue_on_its_key_or_hole() -> None:
    defects = [
        InjectedDefect("swapped_from_to", "key", "BH1", ("S1",)),
        InjectedDefect("dip_sign_flip", "hole", "BH2", ()),
        InjectedDefect("lith_code_typo", "hole", "BH3", ()),
    ]
    issues = [
        _issue(DefectType.FROM_GE_TO, "BH1", "S1"),
        _issue(DefectType.DIP_OUTSIDE_ENVELOPE, "BH2", "BH2@60"),
    ]
    result = score(defects, issues)
    by_type = {t.defect_type: t for t in result.by_type}
    assert by_type["swapped_from_to"].recall == 1.0
    assert by_type["swapped_from_to"].detected_by == {"from_ge_to": 1}
    assert by_type["dip_sign_flip"].recall == 1.0
    assert by_type["lith_code_typo"].recall == 0.0
    assert result.false_positives == ()
    assert result.n_injected == 3
    assert result.n_detected == 2


def test_an_issue_that_matches_no_defect_is_a_false_positive() -> None:
    defects = [InjectedDefect("negative_grade", "key", "BH1", ("S1",))]
    stray = _issue(DefectType.SAMPLE_LENGTH_OUTLIER, "BH9", "S99")
    result = score(defects, [_issue(DefectType.NEGATIVE_ASSAY_VALUE, "BH1", "S1"), stray])
    assert result.false_positives == (stray,)
    assert result.false_positives_by_rule == {"sample_length_outlier": 1}
    assert result.n_issues == 2


def test_recall_is_per_type_and_counts_every_injected_defect() -> None:
    defects = [InjectedDefect("t", "key", "H", (f"S{i}",)) for i in range(4)]
    issues = [_issue(DefectType.FROM_GE_TO, "H", "S0"), _issue(DefectType.FROM_GE_TO, "H", "S1")]
    (only,) = score(defects, issues).by_type
    assert (only.injected, only.detected, only.recall) == (4, 2, 0.5)


def test_a_manifest_round_trips() -> None:
    d = InjectedDefect("collar_elevation_feet", "hole", "BH7", ())
    assert InjectedDefect.from_dict(d.to_dict()) == d
    k = InjectedDefect("date_typo", "key", None, ("B1", "S1"))
    assert InjectedDefect.from_dict(k.to_dict()) == k


def test_markdown_table_lists_every_type_with_recall() -> None:
    defects = [InjectedDefect("a", "key", "H", ("S1",)), InjectedDefect("b", "hole", "H2", ())]
    result = score(defects, [_issue(DefectType.FROM_GE_TO, "H", "S1")])
    text = result.to_markdown({"a": "first kind", "b": "second kind"})
    assert "| a | first kind | 1 | 1 | 100 % |" in text
    assert "| b | second kind | 1 | 0 | 0 % |" in text
