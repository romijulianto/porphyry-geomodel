"""Curation on the generated defective dataset: every defect is handled, the exclusion is minimal."""

from pathlib import Path

from porphyry_geomodel.application.curate_database import CurateDatabase, CuratedRepository
from porphyry_geomodel.domain.curation import CurationParams
from porphyry_geomodel.domain.validation import DefectType
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.curation_store import CsvCurationStore
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
from tests.conftest import small_raw_repository


def test_curation_repairs_everything_except_holes_without_a_survey(
    defective_dir: tuple[Path, SyntheticDataset], tmp_path: Path
) -> None:
    raw_dir, dataset = defective_dir
    raw = small_raw_repository(raw_dir)
    store = CsvCurationStore(tmp_path / "curated", tmp_path / "report")
    summary = CurateDatabase(raw, store, CurationParams()).execute()

    no_survey = {d["hole_id"] for d in dataset.manifest["details"][DefectType.MISSING_SURVEY]}
    # A hole without a survey is no longer excluded (spec 003 AC50): it keeps its planned
    # orientation and is flagged low-confidence so that classification can cap it.
    assert summary.result.excluded == ()
    assert summary.result.low_confidence_holes == no_survey
    assert summary.residual_errors == 0
    holes, rejected = summary.result.database.build_drillholes()
    assert rejected == {}
    _, raw_rejected = raw.load().build_drillholes()
    assert len(raw_rejected) > len(no_survey)  # before curation many more holes were unusable
    assert len(holes) == summary.result.n_holes_in


def test_curated_tables_round_trip_through_the_csv_repository(
    defective_dir: tuple[Path, SyntheticDataset], tmp_path: Path
) -> None:
    raw_dir, _ = defective_dir
    store = CsvCurationStore(tmp_path / "curated", tmp_path / "report")
    summary = CurateDatabase(small_raw_repository(raw_dir), store, CurationParams()).execute()
    reloaded = CsvDrillholeRepository(tmp_path / "curated").load()
    assert [c.hole_id for c in reloaded.collars] == [
        c.hole_id for c in summary.result.database.collars
    ]
    assert len(reloaded.assays) == len(summary.result.database.assays)
    again = CuratedRepository(CsvDrillholeRepository(tmp_path / "curated"), CurationParams())
    assert again.load().build_drillholes()[1] == {}
    report = (tmp_path / "report" / "curation_report.md").read_text(encoding="utf-8")
    assert "Excluded holes" in report
    assert (tmp_path / "report" / "curation_log.csv").exists()
