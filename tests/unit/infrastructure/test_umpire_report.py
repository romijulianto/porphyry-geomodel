"""The umpire chart, summary and report section (spec 005 workstream D, AC98)."""

import json
from dataclasses import replace
from pathlib import Path

from porphyry_geomodel.application.review_qaqc import ReviewQaqc
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.qc_records import QcSample, QcType
from porphyry_geomodel.infrastructure.qaqc_actions_store import CsvQaqcActionStore
from porphyry_geomodel.infrastructure.qaqc_charts import MatplotlibQaqcCharts
from tests.unit.application.fakes import FakeRepository
from tests.unit.application.test_review_umpire import _database


def _with_blank(db: DrillholeDatabase) -> DrillholeDatabase:
    """The charts draw a blank chart on a log scale, so the fixture needs one blank."""
    blank = QcSample(
        sample_id="QBLANK",
        batch_id="B1",
        qc_type=QcType.BLANK,
        cu_pct=0.002,
        au_ppm=0.01,
        preceding_sample_id="S0000",
    )
    return replace(db, qc_samples=(*db.qc_samples, blank))


def test_umpire_charts_summary_and_report_section_are_written(tmp_path: Path) -> None:
    ReviewQaqc(
        FakeRepository(_with_blank(_database(cu_bias=0.12))),
        MatplotlibQaqcCharts(tmp_path / "charts"),
        actions=CsvQaqcActionStore(tmp_path / "actions"),
    ).execute()
    assert (tmp_path / "charts" / "umpire_cu_pct.png").stat().st_size > 1000
    assert (tmp_path / "charts" / "umpire_au_ppm.png").stat().st_size > 1000
    summary = json.loads((tmp_path / "charts" / "qaqc_summary.json").read_text(encoding="utf-8"))
    cu = next(e for e in summary["umpire"]["elements"] if e["element"] == "cu_pct")
    assert cu["n_pairs"] == 120
    assert cu["passed"] is False
    assert "bias" in cu["failures"]
    report = (tmp_path / "actions" / "qaqc_actions.md").read_text(encoding="utf-8")
    assert "## Umpire check" in report
    assert "FAIL: bias" in report
    assert "never replaces an original" in report


def test_no_umpire_section_without_umpire_results(tmp_path: Path) -> None:
    db = _database(cu_bias=0.0)
    flat = DrillholeDatabase(db.collars, db.surveys, db.assays, (), db.qc_samples, db.crms)
    ReviewQaqc(
        FakeRepository(_with_blank(flat)),
        MatplotlibQaqcCharts(tmp_path / "charts"),
        actions=CsvQaqcActionStore(tmp_path / "actions"),
    ).execute()
    assert not (tmp_path / "charts" / "umpire_cu_pct.png").exists()
    assert "Umpire" not in (tmp_path / "actions" / "qaqc_actions.md").read_text(encoding="utf-8")
