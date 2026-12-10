"""The blind defect injector (AC62): its own seed and catalogue, deterministic, exact counts."""

import copy

import pandas as pd
import pytest

from porphyry_geomodel.application.score_blind_defects import InjectedDefect
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.infrastructure.synthetic.blind_defects import (
    CATALOGUE,
    inject_blind_defects,
)
from porphyry_geomodel.infrastructure.synthetic.defects import inject_defects
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from tests.conftest import small_config

SAMPLE_COUNTS = {
    "swapped_from_to": 1,
    "duplicated_assay_row": 1,
    "duplicated_survey_station": 1,
    "collar_elevation_feet": 1,
    "negative_grade": 1,
    "lith_code_typo": 1,
    "batch_cu_in_ppm": 1,
    "batch_date_typo": 1,
    "merged_long_sample": 1,
    "hole_id_whitespace": 1,
}


@pytest.fixture(scope="module")
def clean_tables() -> dict[str, pd.DataFrame]:
    return SyntheticPorphyryGenerator(small_config()).generate(defects=False, truth=False).tables


def _run(tables, seed: int = 11, counts=None):
    work = {k: v.copy() for k, v in tables.items()}
    found = inject_blind_defects(work, counts or SAMPLE_COUNTS, seed)
    return work, found


def test_the_catalogue_is_independent_of_the_original_injector() -> None:
    names = {c.name for c in CATALOGUE}
    assert len(names) == len(CATALOGUE) >= 18
    assert sum(not c.rule_exists for c in CATALOGUE) >= 5  # types no rule was written against
    assert sum(c.overlaps is not None for c in CATALOGUE) >= 3  # and some that resemble old ones
    import inspect

    from porphyry_geomodel.infrastructure.synthetic import defects

    assert "blind" not in inspect.getsource(defects)  # the original injector knows nothing of it
    assert inject_defects is not inject_blind_defects


def test_the_same_seed_gives_the_same_data_and_another_seed_does_not(clean_tables) -> None:
    a, found_a = _run(clean_tables, 11)
    b, found_b = _run(clean_tables, 11)
    _, found_c = _run(clean_tables, 12)
    assert found_a == found_b
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])
    assert found_a != found_c


def test_every_requested_defect_is_injected_and_recorded(clean_tables) -> None:
    _, found = _run(clean_tables)
    by_type = {}
    for d in found:
        by_type.setdefault(d.defect_type, []).append(d)
    assert {k: len(v) for k, v in by_type.items()} == SAMPLE_COUNTS
    for d in found:
        assert d.scope in ("key", "hole")
        assert (d.hole_id is not None) or d.keys
        assert InjectedDefect.from_dict(d.to_dict()) == d


def test_the_injected_changes_are_visible_in_the_tables(clean_tables) -> None:
    work, found = _run(clean_tables)
    by_type = {d.defect_type: d for d in found}
    assay = work["assay"]
    swapped = assay[assay["sample_id"] == by_type["swapped_from_to"].keys[0]].iloc[0]
    assert swapped["from_m"] > swapped["to_m"]
    long = assay[assay["sample_id"] == by_type["merged_long_sample"].keys[0]].iloc[0]
    assert long["to_m"] - long["from_m"] == pytest.approx(8.0)
    h = by_type["hole_id_whitespace"].hole_id
    assert h is not None
    assert (assay["hole_id"] == h + " ").sum() == 1
    ppm = by_type["batch_cu_in_ppm"]
    batch = ppm.keys[0]
    values = pd.to_numeric(assay.loc[assay["batch_id"] == batch, "cu_pct"], errors="coerce")
    assert values.max() > 100.0
    typo = {d.defect_type: d for d in found}["lith_code_typo"]
    assert typo.hole_id is not None
    codes = set(work["lithology"].loc[work["lithology"]["hole_id"] == typo.hole_id, "lith_code"])
    assert codes - set(clean_tables["lithology"]["lith_code"])  # a code that was never there


def test_each_defect_goes_to_its_own_hole_and_the_input_is_not_shared(clean_tables) -> None:
    _, found = _run(clean_tables)
    holes = [d.hole_id for d in found if d.scope == "hole"]
    assert len(holes) == len(set(holes))
    before = copy.deepcopy(clean_tables["assay"])
    _run(clean_tables)
    pd.testing.assert_frame_equal(clean_tables["assay"], before)


def test_unknown_types_and_too_few_holes_are_refused(clean_tables) -> None:
    with pytest.raises(ValueError, match="unknown"):
        _run(clean_tables, counts={"no_such_defect": 1})
    with pytest.raises(ValueError, match="not enough"):
        _run(clean_tables, counts={"swapped_from_to": 99})


def test_the_validator_runs_on_every_type_without_error(clean_tables, tmp_path) -> None:
    """Whatever is injected must still load and validate (a crash would be an invisible miss)."""
    from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
    from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
    from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset

    work, _ = _run(clean_tables)
    write_dataset(SyntheticDataset(work, {"counts": {}, "details": {}}), tmp_path, None)
    db = CsvDrillholeRepository(tmp_path).load()
    issues = [i for r in default_rules() for i in r.check(db)]
    assert issues  # something is found


def test_run_blind_generates_validates_scores_and_writes_the_files(tmp_path) -> None:
    import json

    from porphyry_geomodel.interfaces.validation_cli import _write, run_blind
    from porphyry_geomodel.interfaces.validation_settings import BlindSettings
    from tests.conftest import small_settings

    s = small_settings(tmp_path)
    blind = BlindSettings(seed=5, out_dir=tmp_path / "blind", counts=SAMPLE_COUNTS)
    s = s.model_copy(update={"validation": s.validation.model_copy(update={"blind": blind})})
    result, n_baseline, found = run_blind(s)
    assert n_baseline == 0  # the clean data raises nothing: every issue below is on a defect
    assert result.n_injected == len(found) == sum(SAMPLE_COUNTS.values())
    assert {t.defect_type for t in result.by_type} == set(SAMPLE_COUNTS)
    assert result.false_positives == ()
    manifest = json.loads((tmp_path / "blind" / "raw" / "manifest.json").read_text("utf-8"))
    assert len(manifest["blind"]["defects"]) == len(found)
    path = _write(s, result, n_baseline)
    assert path.read_text("utf-8").startswith("| Defect type")
    summary = json.loads((path.parent / "blind_recall.json").read_text("utf-8"))
    assert summary["n_injected"] == result.n_injected
    by_type = summary["by_type"]
    assert by_type["lith_code_typo"]["detected"] == 0  # no rule: reported, not hidden
    assert by_type["negative_grade"]["detected"] == 1
