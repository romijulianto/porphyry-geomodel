"""The normalised assay store end to end on the small generated dataset (spec 005, AC97, AC98)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.application.curate_database import CurateDatabase
from porphyry_geomodel.domain.assay_store import ResultType, best_values
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.compositing import CompositingParams, composite_hole
from porphyry_geomodel.domain.curation import CurationParams
from porphyry_geomodel.domain.grades import DetectionLimits
from porphyry_geomodel.domain.qaqc import hard_percentile
from porphyry_geomodel.domain.qaqc_actions import assess_batches, reassay_requests
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository
from porphyry_geomodel.infrastructure.curation_store import CsvCurationStore
from porphyry_geomodel.infrastructure.synthetic.generator import (
    SyntheticDataset,
    SyntheticPorphyryGenerator,
)
from tests.conftest import small_config, small_frame, small_raw_repository


@pytest.fixture(scope="module")
def plain_dataset() -> SyntheticDataset:
    """The same deposit without defects: its original values carry no batch bias."""
    return SyntheticPorphyryGenerator(small_config(), small_frame()).generate(
        defects=False, truth=False
    )


@pytest.fixture(scope="module")
def raw_db(defective_dir: tuple[Path, SyntheticDataset]):  # type: ignore[no-untyped-def]
    return small_raw_repository(defective_dir[0]).load()


@pytest.fixture(scope="module")
def curated(  # type: ignore[no-untyped-def]
    raw_db, tmp_path_factory: pytest.TempPathFactory
):
    out = tmp_path_factory.mktemp("store-curation")
    store = CsvCurationStore(out / "curated", out / "report")
    summary = CurateDatabase(_Memory(raw_db), store, CurationParams()).execute()
    return summary, out


class _Memory:
    def __init__(self, db) -> None:  # type: ignore[no-untyped-def]
        self._db = db

    def load(self):  # type: ignore[no-untyped-def]
        return self._db


def test_the_raw_store_has_the_three_tables_and_no_flat_assay(
    defective_dir: tuple[Path, SyntheticDataset],
) -> None:
    raw_dir, dataset = defective_dir
    for name in ("sample", "dispatch", "result"):
        assert (raw_dir / f"{name}.csv").exists()
    assert not (raw_dir / "assay.csv").exists()
    assert set(dataset.tables["result"]["result_type"]) == {
        "original",
        "reassay",
        "umpire",
        "duplicate",
    }


def test_every_qaqc_reassay_request_has_a_reassay_result_and_no_other_sample_has_one(
    raw_db,
) -> None:  # type: ignore[no-untyped-def]
    limits = CurationParams().qaqc_limits
    requests = reassay_requests(raw_db, assess_batches(raw_db, limits), limits)
    requested = {r.sample_id for r in requests}
    reassayed = {r.sample_id for r in raw_db.results if r.result_type is ResultType.REASSAY}
    assert requested
    assert reassayed == requested


def test_reassay_values_are_within_laboratory_precision_of_the_unbiased_original(
    raw_db, plain_dataset: SyntheticDataset
) -> None:  # type: ignore[no-untyped-def]
    original = plain_dataset.tables["result"]
    original = original[original["result_type"] == "original"]
    truth = {(r.sample_id, r.element): float(r.value) for r in original.itertuples()}
    pairs: dict[str, list[tuple[float, float]]] = {"cu": [], "au": []}
    for r in raw_db.results:
        if r.result_type is ResultType.REASSAY and (r.sample_id, r.element) in truth:
            assert r.value is not None
            pairs[r.element].append((truth[(r.sample_id, r.element)], r.value))
    for element, limit in (("cu", 0.05), ("au", 0.05)):  # the pulp duplicate HARD limit
        assert len(pairs[element]) > 20
        assert hard_percentile(pairs[element]) < limit


def test_the_best_value_of_every_sample_without_a_reassay_is_what_the_flat_curation_gave(
    raw_db, curated
) -> None:  # type: ignore[no-untyped-def]
    summary, _ = curated
    flat = CurateDatabase(
        _Memory(replace(raw_db, samples=(), dispatches=(), results=())),
        _NoStore(),
        CurationParams(),
    ).execute()
    reassayed = {c.sample_id for c in summary.result.reassay_changes}
    before = {a.sample_id: a for a in flat.result.database.assays}
    after = {a.sample_id: a for a in summary.result.database.assays}
    assert set(before) == set(after)
    changed = 0
    for sample_id, b in before.items():
        a = after[sample_id]
        if sample_id in reassayed:
            changed += 1
            continue
        assert (a.cu_pct, a.au_ppm, a.cu_flag, a.au_flag) == (
            b.cu_pct,
            b.au_ppm,
            b.cu_flag,
            b.au_flag,
        )
    assert changed == len(reassayed) > 0


def test_compositing_receives_the_same_assays_as_before_for_holes_without_a_reassay(
    raw_db, curated
) -> None:  # type: ignore[no-untyped-def]
    summary, _ = curated
    flat = CurateDatabase(
        _Memory(replace(raw_db, samples=(), dispatches=(), results=())),
        _NoStore(),
        CurationParams(),
    ).execute()
    touched = {c.hole_id for c in summary.result.reassay_changes}
    params, limits = CompositingParams(), DetectionLimits()

    def composites(db) -> dict[str, list[Composite]]:  # type: ignore[no-untyped-def]
        holes, _ = db.build_drillholes()
        return {h.collar.hole_id: composite_hole(h, params, limits) for h in holes}

    new, old = composites(summary.result.database), composites(flat.result.database)
    untouched = set(new) - touched
    assert untouched
    for hole in untouched:
        assert new[hole] == old[hole]
    assert touched  # and the holes with a re-assay are the only ones that can differ


def test_the_curated_extract_writes_the_store_and_the_reassay_effect(curated) -> None:  # type: ignore[no-untyped-def]
    summary, out = curated
    for name in ("sample", "dispatch", "result", "best_value", "assay"):
        assert (out / "curated" / f"{name}.csv").exists()
    effect = pd.read_csv(out / "report" / "reassay_effect.csv")
    assert len(effect) == len(summary.result.reassay_changes) > 0
    report = (out / "report" / "curation_report.md").read_text(encoding="utf-8")
    assert "Assay store and re-assays" in report
    assert "accepted re-assay" in report


def test_the_curated_store_reloads_and_gives_the_same_best_values(curated) -> None:  # type: ignore[no-untyped-def]
    summary, out = curated
    reloaded = CsvDrillholeRepository(out / "curated").load()
    assert len(reloaded.results) == len(summary.result.database.results)
    again = {(b.sample_id, b.element): b for b in best_values(reloaded.results)}
    written = {(b.sample_id, b.element): b for b in summary.result.best_values}
    assert again.keys() == written.keys()
    for key, b in again.items():
        assert b.result_id == written[key].result_id
        if b.value is None:
            assert written[key].value is None
        else:
            assert b.value == pytest.approx(written[key].value, abs=1e-5)  # type: ignore[arg-type]
    # the flat assay agrees with the best value of the reloaded store
    for a in reloaded.assays:
        b = again.get((a.sample_id, "cu"))
        if b is not None and a.cu_pct is not None:
            assert b.value == pytest.approx(a.cu_pct, abs=1e-5)


def test_the_curated_database_raises_no_store_integrity_issue(curated) -> None:  # type: ignore[no-untyped-def]
    summary, _ = curated
    kinds = {i.defect_type.value for i in summary.residual.issues}
    assert not kinds & {
        "result_without_dispatch",
        "dispatch_without_sample",
        "result_unit_mismatch",
        "check_without_original",
    }


def test_umpire_pulps_are_stratified_and_never_the_requested_samples(raw_db) -> None:  # type: ignore[no-untyped-def]
    umpire = {r.sample_id for r in raw_db.results if r.result_type is ResultType.UMPIRE}
    reassayed = {r.sample_id for r in raw_db.results if r.result_type is ResultType.REASSAY}
    assert umpire
    assert not umpire & reassayed
    originals = {
        r.sample_id: r.value
        for r in raw_db.results
        if r.result_type is ResultType.ORIGINAL and r.element == "cu" and r.value is not None
    }
    sent = np.array([originals[s] for s in umpire if s in originals])
    assert (sent < 0.1).any()
    assert (sent >= 0.6).any()  # the check reaches the high-grade stratum
    fraction = len(umpire) / len(originals)
    assert fraction == pytest.approx(0.05, abs=0.03)


class _NoStore:
    def save(self, result, residual) -> None:  # type: ignore[no-untyped-def]
        return None
