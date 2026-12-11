"""The blind defect injector (AC62): its own seed and catalogue, deterministic, exact counts."""

import copy
import functools
from pathlib import Path

import pandas as pd
import pytest

from porphyry_geomodel.application.score_blind_defects import InjectedDefect
from porphyry_geomodel.application.validation import default_rules
from porphyry_geomodel.infrastructure.synthetic.assay_store import flatten_originals
from porphyry_geomodel.infrastructure.synthetic.blind_defects import (
    CATALOGUE,
    inject_blind_defects,
)
from porphyry_geomodel.infrastructure.synthetic.defects import inject_defects
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticPorphyryGenerator
from tests.conftest import small_config, small_frame, small_raw_repository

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
    "collar_xy_swapped": 1,
    "height_without_geoid": 1,
}


@pytest.fixture(scope="module")
def clean_tables() -> dict[str, pd.DataFrame]:
    """Delivered as the surveyors deliver: SRGI2013 collar fixes, readings in their own north."""
    frame = small_frame()
    return (
        SyntheticPorphyryGenerator(small_config(), frame)
        .generate(defects=False, truth=False)
        .tables
    )


@functools.cache
def _undulation(easting: float, northing: float) -> float:
    return small_frame().georeference.undulations([easting], [northing])[0]


def _run(tables, seed: int = 11, counts=None):
    work = {k: v.copy() for k, v in tables.items()}
    found = inject_blind_defects(work, counts or SAMPLE_COUNTS, seed, _undulation)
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
    assay = flatten_originals(work)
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


def test_collar_defects_touch_the_delivered_fix_not_a_derived_mine_grid(clean_tables) -> None:
    """The raw collar carries the SRGI2013 fix and ellipsoidal height, not x_mine/y_mine/z_rl."""
    assert "x_mine" not in clean_tables["collar"].columns
    work, found = _run(clean_tables)
    by_type = {d.defect_type: d for d in found}
    before = clean_tables["collar"].set_index("hole_id")
    after = work["collar"].set_index("hole_id")
    feet = by_type["collar_elevation_feet"].hole_id
    assert float(after.loc[feet, "ellipsoidal_height_m"]) == pytest.approx(
        float(before.loc[feet, "ellipsoidal_height_m"]) / 0.3048, abs=1e-3
    )
    swapped = by_type["collar_xy_swapped"].hole_id
    assert after.loc[swapped, "easting"] == before.loc[swapped, "northing"]
    assert after.loc[swapped, "northing"] == before.loc[swapped, "easting"]
    no_geoid = by_type["height_without_geoid"].hole_id
    drop = float(before.loc[no_geoid, "ellipsoidal_height_m"]) - float(
        after.loc[no_geoid, "ellipsoidal_height_m"]
    )
    assert 20.0 < drop < 80.0  # the geoid undulation at the site, lost from the height


def test_survey_defects_change_the_reading_in_its_own_north_reference(clean_tables) -> None:
    counts = {"azimuth_reversed": 1, "dip_sign_flip": 1}
    work, found = _run(clean_tables, counts=counts)
    hole = {d.defect_type: d.hole_id for d in found}["azimuth_reversed"]
    s0 = clean_tables["survey"]
    s1 = work["survey"]
    changed = s1[(s1["hole_id"] == hole) & (s1["azimuth"] != s0.loc[s1.index, "azimuth"])]
    assert len(changed) == 1
    row = changed.index[0]
    assert (float(s1.loc[row, "azimuth"]) - float(s0.loc[row, "azimuth"])) % 360.0 == pytest.approx(
        180.0
    )
    assert s1.loc[row, "north_ref"] == s0.loc[row, "north_ref"]  # the reference is untouched


def test_each_defect_goes_to_its_own_hole_and_the_input_is_not_shared(clean_tables) -> None:
    _, found = _run(clean_tables)
    holes = [d.hole_id for d in found if d.scope == "hole"]
    assert len(holes) == len(set(holes))
    before = copy.deepcopy(clean_tables["result"])
    _run(clean_tables)
    pd.testing.assert_frame_equal(clean_tables["result"], before)


def test_unknown_types_and_too_few_holes_are_refused(clean_tables) -> None:
    with pytest.raises(ValueError, match="unknown"):
        _run(clean_tables, counts={"no_such_defect": 1})
    with pytest.raises(ValueError, match="not enough"):
        _run(clean_tables, counts={"swapped_from_to": 99})


def test_the_validator_runs_on_every_type_without_error(clean_tables, tmp_path) -> None:
    """Whatever is injected must still load and validate (a crash would be an invisible miss)."""
    from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
    from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset

    work, _ = _run(clean_tables)
    write_dataset(SyntheticDataset(work, {"counts": {}, "details": {}}), tmp_path, None)
    db = small_raw_repository(tmp_path).load()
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
    path = _write(s, result, n_baseline, Path("configs/ci-small.yaml"))
    assert path.read_text("utf-8").startswith("| Defect type")
    summary = json.loads((path.parent / "blind_recall.json").read_text("utf-8"))
    assert summary["n_injected"] == result.n_injected
    by_type = summary["by_type"]
    assert by_type["lith_code_typo"]["detected"] == 0  # no rule: reported, not hidden
    assert by_type["negative_grade"]["detected"] == 1
