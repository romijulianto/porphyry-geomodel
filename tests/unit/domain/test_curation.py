"""Curation rules: each defect type has an explicit, logged repair or exclusion."""

from dataclasses import replace

import numpy as np

from porphyry_geomodel.domain.curation import CurationParams, curate_database
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar, ValueFlag
from tests.unit.application.fakes import clean_database

PARAMS = CurationParams()


def _rules(result) -> set[str]:  # type: ignore[no-untyped-def]
    return {a.rule for a in result.actions}


def test_clean_database_is_unchanged_and_nothing_is_excluded() -> None:
    db = clean_database()
    result = curate_database(db, PARAMS)
    assert result.database.collars == db.collars
    assert result.database.assays == db.assays
    assert result.excluded == ()
    assert result.actions == ()


def test_duplicate_collar_keeps_the_first_record_and_logs_it() -> None:
    db = clean_database()
    dup = replace(db.collars[3], x=db.collars[3].x + 0.8)
    db = replace(db, collars=(*db.collars, dup))
    result = curate_database(db, PARAMS)
    assert [c.hole_id for c in result.database.collars].count(dup.hole_id) == 1
    assert result.database.collars[3] == db.collars[3]
    assert "drop_duplicate_collar" in _rules(result)


def _dtm(x, y):  # type: ignore[no-untyped-def]
    """A DTM with relief: 0.3 m rise per metre east, so neighbouring collars say nothing."""
    return 1400.0 + 0.3 * np.asarray(x, dtype=float)


def test_collar_elevation_is_checked_against_the_dtm_not_the_neighbours() -> None:
    """Spec 003 (AC50): with hundreds of metres of relief a neighbour is no reference."""
    db = clean_database(16)
    collars = [replace(c, z=float(_dtm(c.x, c.y))) for c in db.collars]
    collars[5] = replace(collars[5], z=collars[5].z + 85.0)
    result = curate_database(replace(db, collars=tuple(collars)), PARAMS, terrain=_dtm)
    fixed = result.database.collars[5]
    assert abs(fixed.z - float(_dtm(fixed.x, fixed.y))) < 1e-9  # provisional DTM level
    assert [a.rule for a in result.actions].count("provisional_collar_elevation_from_dtm") == 1
    (query,) = [q for q in result.queries if q.rule == "provisional_collar_elevation_from_dtm"]
    assert (query.owner, query.status.value) == ("survey", "open")
    sound = [replace(c, z=float(_dtm(c.x, c.y))) for c in db.collars]
    untouched = curate_database(replace(db, collars=tuple(sound)), PARAMS, terrain=_dtm)
    assert untouched.actions == ()  # a sloping surface is not an outlier
    no_dtm = curate_database(replace(db, collars=tuple(collars)), PARAMS)
    assert "provisional_collar_elevation_from_dtm" not in _rules(no_dtm)


def test_reversed_interval_is_swapped() -> None:
    db = clean_database()
    a = db.assays[4]
    assays = list(db.assays)
    assays[4] = replace(a, from_m=a.to_m, to_m=a.from_m)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    assert result.database.assays[4].from_m == a.from_m
    assert result.database.assays[4].to_m == a.to_m
    assert "swap_reversed_interval" in _rules(result)


def test_interval_beyond_hole_depth_is_quarantined_not_clipped() -> None:
    db = clean_database()
    last = max(i for i, a in enumerate(db.assays) if a.hole_id == "H00")
    assays = list(db.assays)
    assays[last] = replace(assays[last], to_m=assays[last].to_m + 2.0)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    kept = [a for a in result.database.assays if a.hole_id == "H00"]
    assert all(a.to_m <= 20.0 for a in kept)  # the over-long sample is held out, never shortened
    assert len(kept) == len([a for a in db.assays if a.hole_id == "H00"]) - 1
    assert "quarantine_interval_beyond_depth" in _rules(result)


def test_overlap_quarantines_both_intervals_and_trims_nothing() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], to_m=assays[3].to_m + 1.0)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    kept = {a.sample_id: a for a in result.database.assays}
    assert db.assays[3].sample_id not in kept
    assert db.assays[4].sample_id not in kept
    assert all(
        a.to_m - a.from_m == db.assays[i].to_m - db.assays[i].from_m
        for i, a in enumerate(db.assays)
        if a.sample_id in kept
    )  # no surviving sample changed length
    assert "quarantine_overlapping_interval" in _rules(result)


def test_gap_is_retained_and_logged_without_inventing_samples() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], from_m=assays[3].from_m + 0.6)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    assert result.database.assays[3].from_m == assays[3].from_m
    assert "gap_retained" in _rules(result)


def test_duplicate_sample_id_gets_a_unique_suffix_on_the_later_record() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[7] = replace(assays[7], sample_id=assays[2].sample_id)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    ids = [a.sample_id for a in result.database.assays]
    assert len(ids) == len(set(ids))
    assert result.database.assays[2].sample_id == assays[2].sample_id
    assert "rename_duplicate_sample_id" in _rules(result)


def test_bdl_string_becomes_half_detection_limit_and_sentinel_becomes_missing() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[1] = replace(assays[1], au_ppm=0.005, au_flag=ValueFlag.BELOW_DETECTION)
    assays[2] = replace(assays[2], cu_pct=None, cu_flag=ValueFlag.SENTINEL)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    bdl = result.database.assays[1]
    assert bdl.au_ppm == PARAMS.detection_limits.au_ppm / 2.0
    assert bdl.au_flag is ValueFlag.BELOW_DETECTION
    sentinel = result.database.assays[2]
    assert sentinel.cu_pct is None
    assert sentinel.cu_flag is ValueFlag.MISSING
    assert {"bdl_to_half_dl", "sentinel_to_missing"} <= _rules(result)


def test_hole_without_survey_is_excluded_but_listed() -> None:
    db = clean_database()
    surveys = tuple(s for s in db.surveys if s.hole_id != "H02")
    result = curate_database(replace(db, surveys=surveys), PARAMS)
    assert [e.hole_id for e in result.excluded] == ["H02"]
    assert "missing survey" in result.excluded[0].reason
    assert all(c.hole_id != "H02" for c in result.database.collars)
    assert all(a.hole_id != "H02" for a in result.database.assays)


def test_orphan_records_are_dropped() -> None:
    db = clean_database()
    orphan_collars = tuple(c for c in db.collars if c.hole_id != "H01")
    result = curate_database(replace(db, collars=orphan_collars), PARAMS)
    assert all(a.hole_id != "H01" for a in result.database.assays)
    assert "drop_orphan_record" in _rules(result)


def test_curated_database_always_builds_without_rejected_holes() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], to_m=assays[3].to_m + 1.0)
    assays[15] = replace(assays[15], from_m=assays[15].to_m, to_m=assays[15].from_m)
    collars = [*db.collars, Collar("H00", 1.0, 1.0, 1400.0, 20.0)]
    result = curate_database(replace(db, assays=tuple(assays), collars=tuple(collars)), PARAMS)
    holes, rejected = result.database.build_drillholes()
    assert rejected == {}
    assert len(holes) == len(result.database.collars)


def test_curation_is_idempotent() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], to_m=assays[3].to_m + 1.0)
    first = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    second = curate_database(first.database, PARAMS)
    assert second.database == first.database
    assert second.excluded == ()


def test_result_counts_actions_by_rule() -> None:
    db = clean_database()
    assays = list(db.assays)
    assays[3] = replace(assays[3], to_m=assays[3].to_m + 1.0)
    result = curate_database(replace(db, assays=tuple(assays)), PARAMS)
    assert (
        result.counts_by_rule()["quarantine_overlapping_interval"] == 1
    )  # one query, two held out
    assert isinstance(result.database, DrillholeDatabase)
