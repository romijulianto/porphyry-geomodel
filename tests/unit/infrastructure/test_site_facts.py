"""Home-page facts read from the pipeline outputs."""

import json
from pathlib import Path

from porphyry_geomodel.infrastructure.site.facts import collect_facts


def test_the_home_page_headline_reads_the_all_class_row(tmp_path: Path) -> None:
    def row(klass: str, rmse: float) -> dict[str, object]:
        m = {"n": 10, "rmse": rmse, "bias": 0.0, "mae": rmse, "correlation": 0.9}
        return {"domain": "ALL", "element": "cu", "resource_class": klass,
                "metrics": {"ok": m, "nn": m, "idw": m}}  # fmt: skip

    est = tmp_path / "outputs" / "estimation"
    est.mkdir(parents=True)
    rows = [row("all", 0.04), row("Indicated", 0.03), row("Inferred", 0.09)]
    (est / "validation.json").write_text(json.dumps({"truth": rows}), encoding="utf-8")
    facts = collect_facts(tmp_path / "raw", tmp_path / "processed", tmp_path / "outputs")
    assert facts.cu_rmse_ok == 0.04


# -- injected-defect detection and the blind set, computed from the run (spec 005 B, AC91) ------

ISSUE_HEADER = "defect_type,severity,table,hole_id,key,message\n"


def _run_outputs(
    tmp_path: Path, issues: list[tuple[str, str, str]], qaqc: dict[str, object] | None = None
) -> tuple[Path, Path, Path]:
    """A tiny run: three validator defects, a biased batch, a contaminated blank, a mislabel."""
    raw, outputs = tmp_path / "raw", tmp_path / "outputs"
    (outputs / "validation").mkdir(parents=True)
    (outputs / "qaqc").mkdir(parents=True)
    raw.mkdir()
    manifest = {
        "counts": {
            "from_ge_to": 1,
            "bdl_string": 2,
            "biased_crm_batch": 1,
            "blank_contamination": 1,
            "crm_mislabel": 1,
        },
        "details": {
            "from_ge_to": [{"hole_id": "BH002", "sample_id": "S1"}],
            "bdl_string": [{"element": "au", "sample_id": "S2"}, {"element": "au", "sample_id": "S3"}],
            "biased_crm_batch": [{"batch_id": "B0049"}],
            "blank_contamination": [{"sample_id": "S9"}],
            "crm_mislabel": [{"sample_id": "S8", "labelled_as": "L", "true_crm": "H"}],
        },
    }  # fmt: skip
    (raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    rows = "".join(f"{t},error,assay,{h},{k},m\n" for t, h, k in issues)
    (outputs / "validation" / "issues.csv").write_text(ISSUE_HEADER + rows, encoding="utf-8")
    summary = qaqc or {
        "flagged_batches": ["B0049"],
        "contaminated_blanks": ["S9"],
        "mislabels": [{"sample_id": "S8", "labelled_as": "L", "matches": "H"}],
    }
    (outputs / "qaqc" / "qaqc_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    return raw, tmp_path / "processed", outputs


ALL_ISSUES = [
    ("from_ge_to", "BH002", "S1"),
    ("bdl_string", "BH006", "S2"),
    ("bdl_string", "BH007", "S3"),
]


def test_detection_counts_every_injected_defect_found_by_a_matching_rule(tmp_path: Path) -> None:
    raw, processed, outputs = _run_outputs(tmp_path, ALL_ISSUES)
    d = collect_facts(raw, processed, outputs).detection
    assert d is not None
    assert (d.n_injected, d.n_detected, d.n_types) == (6, 6, 5)
    assert d.all_found
    assert (
        d.statement() == "all 6 injected defects of 5 types found by rules written for those types"
    )


def test_a_missed_defect_is_reported_as_a_fraction_not_as_all(tmp_path: Path) -> None:
    raw, processed, outputs = _run_outputs(tmp_path, ALL_ISSUES[:2])  # the issue on S3 is missing
    d = collect_facts(raw, processed, outputs).detection
    assert d is not None
    assert (d.n_injected, d.n_detected) == (6, 5)
    assert not d.all_found
    assert (
        d.statement() == "5 of 6 injected defects of 5 types found by rules written for those types"
    )
    missed = [t for t in d.by_type if t.detected < t.injected]
    assert [(t.defect_type, t.injected, t.detected) for t in missed] == [("bdl_string", 2, 1)]


def test_an_issue_of_another_type_on_the_same_sample_does_not_count(tmp_path: Path) -> None:
    wrong = [
        ("from_ge_to", "BH002", "S1"),
        ("sentinel_value", "BH006", "S2"),
        ("bdl_string", "BH007", "S3"),
    ]
    raw, processed, outputs = _run_outputs(tmp_path, wrong)
    d = collect_facts(raw, processed, outputs).detection
    assert d is not None
    assert d.n_detected == 5


def test_qaqc_defects_are_found_through_the_qaqc_summary(tmp_path: Path) -> None:
    summary = {"flagged_batches": [], "contaminated_blanks": [], "mislabels": []}
    raw, processed, outputs = _run_outputs(tmp_path, ALL_ISSUES, summary)
    d = collect_facts(raw, processed, outputs).detection
    assert d is not None
    assert d.n_detected == 3
    assert d.n_injected == 6


def test_no_manifest_means_no_detection_claim(tmp_path: Path) -> None:
    assert collect_facts(tmp_path / "raw", tmp_path / "p", tmp_path / "o").detection is None


def _blind(outputs: Path, run: str | None) -> None:
    (outputs / "blind").mkdir(parents=True, exist_ok=True)
    payload = {
        "n_injected": 87, "n_detected": 61, "recall": 61 / 87, "false_positives": 0,
        "by_type": {f"t{i}": {} for i in range(29)}, "run": run,
    }  # fmt: skip
    (outputs / "blind" / "blind_recall.json").write_text(json.dumps(payload), encoding="utf-8")


def test_blind_result_is_read_from_the_blind_output_of_the_same_run(tmp_path: Path) -> None:
    raw, processed, outputs = _run_outputs(tmp_path, ALL_ISSUES)
    _blind(outputs, "configs/default.yaml")
    b = collect_facts(raw, processed, outputs, run="configs/default.yaml").blind
    assert b is not None
    assert (b.n_detected, b.n_injected, b.false_positives) == (61, 87, 0)
    assert b.statement() == "blind set: 61 of 87 found (70 %), 0 false positives"


def test_blind_result_of_another_run_is_not_shown(tmp_path: Path) -> None:
    raw, processed, outputs = _run_outputs(tmp_path, ALL_ISSUES)
    _blind(outputs, "configs/default.yaml")
    assert collect_facts(raw, processed, outputs, run="configs/ci-small.yaml").blind is None
    assert collect_facts(raw, processed, outputs).blind is not None  # no run named: no check
