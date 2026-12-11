"""AC2 determinism, AC3 validator vs manifest, AC4 QA/QC flags, repository round trip."""

import hashlib
from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.application.settings import QaqcThresholds
from porphyry_geomodel.application.validate_database import ValidateDatabase
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.domain.validation import DefectType
from porphyry_geomodel.infrastructure.csv_repository import parse_assay_cell
from porphyry_geomodel.infrastructure.qaqc_charts import MatplotlibQaqcCharts
from porphyry_geomodel.infrastructure.reports import FileValidationReportWriter
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.dtm import SyntheticDtm
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from tests.conftest import small_config, small_frame, small_raw_repository

VALIDATOR_TYPES = [
    DefectType.OVERLAPPING_INTERVAL,
    DefectType.INTERVAL_GAP,
    DefectType.FROM_GE_TO,
    DefectType.INTERVAL_BEYOND_DEPTH,
    DefectType.MISSING_SURVEY,
    DefectType.DUPLICATE_COLLAR,
    DefectType.DUPLICATE_SAMPLE_ID,
    DefectType.BDL_STRING,
    DefectType.SENTINEL_VALUE,
    DefectType.COLLAR_ELEVATION_OUTLIER,
]


def _hashes(directory: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.glob("*"))}


def _generate(seed: int, out: Path) -> dict[str, str]:
    dataset = SyntheticPorphyryGenerator(small_config(seed), small_frame()).generate(truth=False)
    write_dataset(dataset, out, None)
    return _hashes(out)


def test_ac2_same_seed_gives_byte_identical_files_and_other_seed_differs(tmp_path: Path) -> None:
    a = _generate(1, tmp_path / "a")
    b = _generate(1, tmp_path / "b")
    c = _generate(2, tmp_path / "c")
    assert set(a) == {
        "collar.csv",
        "survey.csv",
        "sample.csv",
        "dispatch.csv",
        "result.csv",
        "lithology.csv",
        "alteration.csv",
        "recovery.csv",
        "density.csv",
        "seqcu.csv",
        "multielement.csv",
        "qc.csv",
        "crm.csv",
        "manifest.json",
    }
    assert a == b
    for name in ("collar.csv", "survey.csv", "result.csv", "lithology.csv", "qc.csv"):
        assert a[name] != c[name], name


def test_true_field_is_deterministic_and_masks_air() -> None:
    cfg = small_config()
    gen = SyntheticPorphyryGenerator(cfg)
    t1 = gen.generate(truth=True).truth
    t2 = SyntheticPorphyryGenerator(cfg).generate(truth=True).truth
    assert np.array_equal(t1["cu_pct"], t2["cu_pct"], equal_nan=True)
    assert np.isnan(t1["cu_pct"]).any()
    assert np.nanmin(t1["cu_pct"]) > 0.0
    assert t1["unit"].shape == t1["cu_pct"].shape


def test_ac3_validator_counts_match_the_manifest(defective_dir, tmp_path: Path) -> None:
    directory, dataset = defective_dir
    report = ValidateDatabase(
        small_raw_repository(directory),
        FileValidationReportWriter(tmp_path),
        default_rules(SyntheticDtm(small_config()), 10.0),  # collar RLs are checked against the DTM
    ).execute()
    counts = report.counts_by_type()
    manifest = dataset.manifest["counts"]
    for defect in VALIDATOR_TYPES:
        assert counts.get(defect, 0) == manifest[defect.value] > 0, defect
    assert set(counts) == set(VALIDATOR_TYPES)
    assert (tmp_path / "validation_report.md").read_text(encoding="utf-8").startswith("# Drillhole")
    assert (
        len((tmp_path / "issues.csv").read_text(encoding="utf-8").splitlines())
        == len(report.issues) + 1
    )


def test_ac3_defect_free_variant_has_zero_issues(clean_dir, tmp_path: Path) -> None:
    report = ValidateDatabase(
        small_raw_repository(clean_dir), FileValidationReportWriter(tmp_path)
    ).execute()
    assert report.error_count == 0
    assert report.is_clean
    assert "No issues found" in (tmp_path / "validation_report.md").read_text(encoding="utf-8")


def test_ac4_biased_batch_and_blank_contamination_are_flagged(
    defective_dir, tmp_path: Path
) -> None:
    directory, dataset = defective_dir
    charts = MatplotlibQaqcCharts(tmp_path)
    review = ReviewQaqc(small_raw_repository(directory), charts, QaqcThresholds()).execute()
    manifest = dataset.manifest["details"]
    biased = {d["batch_id"] for d in manifest[DefectType.BIASED_CRM_BATCH.value]}
    contaminated = {d["sample_id"] for d in manifest[DefectType.BLANK_CONTAMINATION.value]}
    assert set(review.flagged_batches) == biased
    assert set(review.contaminated_blanks) == contaminated
    for name in (
        "crm_control_cu_pct.png",
        "crm_control_au_ppm.png",
        "blank_cu_pct.png",
        "blank_au_ppm.png",
        "duplicates.png",
        "qaqc_summary.json",
    ):
        assert (tmp_path / name).stat().st_size > 0, name


def test_ac4_clean_variant_has_no_flags(clean_dir, tmp_path: Path) -> None:
    review = ReviewQaqc(small_raw_repository(clean_dir), MatplotlibQaqcCharts(tmp_path)).execute()
    assert review.flagged_batches == ()
    assert review.contaminated_blanks == ()
    assert all(p < 0.15 for p in review.hard_p90.values())


def test_repository_parses_cells_and_loads_all_tables(defective_dir) -> None:
    directory, dataset = defective_dir
    db = small_raw_repository(directory).load()
    # the assay table also carries the intervals that were not sampled (core loss, status NS)
    assert (
        len(db.assays) == dataset.manifest["n_samples"] + dataset.manifest["n_unsampled_intervals"]
    )
    assert len(db.qc_samples) == dataset.manifest["n_qc_samples"]
    assert len(db.crms) == 3
    assert any(a.au_flag is ValueFlag.BELOW_DETECTION for a in db.assays)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.25", (0.25, ValueFlag.OK)),
        ("<0.005", (0.005, ValueFlag.BELOW_DETECTION)),
        ("-99", (None, ValueFlag.SENTINEL)),
        ("", (None, ValueFlag.MISSING)),
        ("n/a", (None, ValueFlag.MISSING)),
        ("<x", (None, ValueFlag.MISSING)),
    ],
)
def test_parse_assay_cell(raw: str, expected: tuple[float | None, ValueFlag]) -> None:
    assert parse_assay_cell(raw) == expected


def test_geology_is_consistent_with_the_spec() -> None:
    """Unit and weathering logs follow the specified geometry (spot checks on the small set)."""
    dataset = SyntheticPorphyryGenerator(small_config()).generate(defects=False, truth=False)
    lith = dataset.tables["lithology"]
    # spec 003 AC46: a late porphyry phase (PO2) and a breccia (BRX) are logged too
    assert set(lith["lith_code"]) <= {"AND", "VCL", "POR", "DYK", "PO2", "BRX"}
    assert {"POR", "DYK", "PO2"} <= set(lith["lith_code"])
    shallow = lith[lith["from_m"] < 5.0]
    # the paleo-water-table is flatter than the ground, so a valley can start in fresh rock
    assert set(shallow["weathering"]) <= {"LCH", "OXD", "HYP"}
    assert shallow["weathering"].isin(["LCH", "OXD"]).mean() > 0.6
    assert not (lith[lith["lith_code"] == "POR"]["weathering"] != "HYP").any()


def test_committed_dataset_matches_its_manifest(tmp_path: Path) -> None:
    """The synthetic CSVs shipped in data/raw validate to exactly the manifest counts."""
    import json

    from porphyry_geomodel.interfaces.georeference import raw_repository
    from porphyry_geomodel.interfaces.settings import Settings
    from tests.conftest import ROOT

    raw = ROOT / "data" / "raw"
    manifest = json.loads((raw / "manifest.json").read_text(encoding="utf-8"))
    report = ValidateDatabase(
        raw_repository(Settings.from_yaml(ROOT / "configs" / "default.yaml"), raw),
        FileValidationReportWriter(tmp_path),
        default_rules(SyntheticDtm(SyntheticConfig()), 10.0),
    ).execute()
    counts = report.counts_by_type()
    for defect in VALIDATOR_TYPES:
        assert counts.get(defect, 0) == manifest["counts"][defect.value]


def test_certified_reference_values_survive_write_and_read_unchanged(tmp_path: Path) -> None:
    """The CRM table keeps its certified values and SDs exactly (the other tables stay at 2 dp)."""
    cfg = small_config(1)
    write_dataset(SyntheticPorphyryGenerator(cfg).generate(truth=False), tmp_path, None)
    loaded = {c.crm_id: c for c in small_raw_repository(tmp_path).load().crms}
    assert set(loaded) == {c.crm_id for c in cfg.qaqc.crms}
    for spec in cfg.qaqc.crms:
        crm = loaded[spec.crm_id]
        assert crm.cu_cert == spec.cu_cert
        assert crm.cu_sd == spec.cu_sd
        assert crm.au_cert == spec.au_cert
        assert crm.au_sd == spec.au_sd
