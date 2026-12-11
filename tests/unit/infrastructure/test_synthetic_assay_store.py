"""The generator writes the normalised assay store (spec 005 workstream D, AC97 and AC98)."""

import itertools
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.infrastructure.synthetic.assay_store import (
    StoreParams,
    normalise_assay,
    pick_umpire_samples,
    umpire_results,
)
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig, UmpireConfig
from porphyry_geomodel.infrastructure.synthetic.generator import SyntheticDataset
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset


def _flat() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sample_id": ["S1", "S2", "NS-H1-0004.0"],
            "hole_id": ["H1", "H1", "H1"],
            "from_m": [0.0, 2.0, 4.0],
            "to_m": [2.0, 4.0, 6.0],
            "cu_pct": ["0.1234", "-99", ""],
            "au_ppm": ["<0.005", "0.250", ""],
            "batch_id": ["B0001", "B0001", ""],
            "lab_method": ["FA30-AAS / 4A-ICP", "FA30-AAS / 4A-ICP", ""],
            "certificate_no": ["LFN-2026-0001", "LFN-2026-0001", ""],
            "received_on": ["2026-03-11", "2026-03-11", ""],
            "reported_on": ["2026-03-29", "2026-03-29", ""],
            "sample_status": ["ASSAYED", "ASSAYED", "NS"],
        }
    )


def test_normalising_gives_one_sample_row_per_interval_including_unsampled_ones() -> None:
    store = normalise_assay(_flat(), StoreParams.from_config(SyntheticConfig()))
    assert list(store["sample"]["sample_id"]) == ["S1", "S2", "NS-H1-0004.0"]
    assert list(store["sample"]["sample_status"]) == ["ASSAYED", "ASSAYED", "NS"]


def test_an_unsampled_interval_has_neither_a_dispatch_nor_a_result() -> None:
    store = normalise_assay(_flat(), StoreParams.from_config(SyntheticConfig()))
    assert "NS-H1-0004.0" not in set(store["dispatch"]["sample_id"])
    assert "NS-H1-0004.0" not in set(store["result"]["sample_id"])


def test_a_dispatch_names_the_batch_laboratory_method_and_a_date_before_receipt() -> None:
    store = normalise_assay(_flat(), StoreParams.from_config(SyntheticConfig()))
    d = store["dispatch"].iloc[0]
    assert (d["sample_id"], d["batch_id"], d["laboratory"]) == ("S1", "B0001", "LFN")
    assert d["lab_method"] == "FA30-AAS / 4A-ICP"
    assert d["dispatched_on"] == "2026-03-08"  # received 2026-03-11, three days of shipping


def test_each_sampled_interval_has_one_original_result_per_element_kept_as_delivered() -> None:
    store = normalise_assay(_flat(), StoreParams.from_config(SyntheticConfig()))
    r = store["result"]
    assert len(r) == 4
    assert set(r["result_type"]) == {"original"}
    assert r["result_id"].is_unique
    by = {(x.sample_id, x.element): x for x in r.itertuples()}
    assert by[("S1", "cu")].value == "0.1234"
    assert by[("S2", "cu")].value == "-99"  # the sentinel is delivered as it is
    assert by[("S1", "au")].value == "<0.005"
    assert (by[("S1", "cu")].unit, by[("S1", "au")].unit) == ("pct", "ppm")
    assert (by[("S1", "cu")].method, by[("S1", "au")].method) == ("4A-ICP", "FA30-AAS")
    assert by[("S1", "cu")].detection_limit == "0.001"
    assert by[("S1", "au")].detection_limit == "0.005"
    assert by[("S1", "cu")].certificate_no == "LFN-2026-0001"
    assert by[("S1", "cu")].reported_on == "2026-03-29"


def _routine(n: int = 4000, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cu = np.exp(rng.normal(np.log(0.15), 1.0, n))
    return pd.DataFrame({"sample_id": [f"S{i:05d}" for i in range(n)], "cu_pct": cu})


def test_the_umpire_share_is_stratified_by_grade() -> None:
    cfg = UmpireConfig(fraction=0.05, strata_cu_pct=(0.1, 0.3, 0.6), min_per_stratum=1)
    routine = _routine()
    chosen = pick_umpire_samples(routine, set(), cfg, np.random.default_rng(3))
    edges = [0.0, 0.1, 0.3, 0.6, np.inf]
    cu = routine.set_index("sample_id")["cu_pct"]
    for lo, hi in itertools.pairwise(edges):
        in_stratum = cu[(cu >= lo) & (cu < hi)]
        picked = in_stratum.index.intersection(chosen)
        assert len(picked) == pytest.approx(0.05 * len(in_stratum), abs=1.0)
    assert len(chosen) == len(set(chosen))


def test_a_small_stratum_still_sends_the_minimum_number_of_pulps() -> None:
    cfg = UmpireConfig(fraction=0.05, strata_cu_pct=(0.1, 0.3, 1.5), min_per_stratum=20)
    routine = _routine()
    cu = routine.set_index("sample_id")["cu_pct"]
    chosen = pick_umpire_samples(routine, set(), cfg, np.random.default_rng(3))
    top = cu[cu >= 1.5].index
    assert len(top) >= 20  # the fixture has enough high-grade samples
    assert len(top.intersection(chosen)) == 20


def test_samples_on_the_re_assay_list_are_not_sent_to_the_umpire() -> None:
    routine = _routine()
    excluded = set(routine["sample_id"][:2000])
    chosen = pick_umpire_samples(routine, excluded, UmpireConfig(), np.random.default_rng(3))
    assert not set(chosen) & excluded


def test_umpire_results_carry_the_second_laboratorys_bias_and_precision() -> None:
    cfg = SyntheticConfig()
    u = UmpireConfig(cu_bias=0.04, cu_sd=0.02, au_bias=-0.03, au_sd=0.03)
    n = 3000
    rng = np.random.default_rng(11)
    truth = pd.DataFrame(
        {
            "sample_id": [f"S{i:05d}" for i in range(n)],
            "cu_pct": np.exp(rng.normal(np.log(0.4), 0.8, n)),
            "au_ppm": np.exp(rng.normal(np.log(0.3), 0.8, n)),
            "reported_on": "2026-03-29",
        }
    )
    built = umpire_results(truth, u, cfg, np.random.default_rng(5), first_result_no=1)
    r = built.result
    assert set(r["result_type"]) == {"umpire"}
    cu = r[r["element"] == "cu"].set_index("sample_id")["value"].astype(float)
    ratio = cu / truth.set_index("sample_id")["cu_pct"].loc[cu.index]
    assert ratio.mean() == pytest.approx(1.04, abs=0.005)
    assert np.log(ratio).std() == pytest.approx(0.02, abs=0.003)
    assert set(built.dispatch["laboratory"]) == {"UMP"}
    assert built.dispatch["batch_id"].str.startswith("U").all()
    assert r["certificate_no"].str.startswith("UMP-").all()


def test_writing_a_dataset_removes_a_stale_flat_assay_table(
    defective_dir: tuple[Path, SyntheticDataset],
) -> None:
    """An old ``assay.csv`` beside the new store would make the repository read the old layout."""
    out, dataset = defective_dir
    stale = out / "assay.csv"
    stale.write_text("sample_id\nS1\n", encoding="utf-8")
    write_dataset(dataset, out, None)
    assert not stale.exists()
    assert (out / "result.csv").exists()
