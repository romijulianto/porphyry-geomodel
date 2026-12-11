"""The repository reads the normalised assay store and hands the domain the original results."""

from pathlib import Path

import pandas as pd

from porphyry_geomodel.domain.assay_store import ResultType
from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.infrastructure.csv_repository import CsvDrillholeRepository


def _write(path: Path, name: str, rows: list[dict[str, str]], columns: list[str]) -> None:
    pd.DataFrame(rows, columns=columns).to_csv(path / f"{name}.csv", index=False)


def _result(
    rid: str, sample: str, element: str, value: str, kind: str, batch: str
) -> dict[str, str]:
    return {
        "result_id": rid,
        "sample_id": sample,
        "element": element,
        "value": value,
        "unit": "pct" if element == "cu" else "ppm",
        "detection_limit": "0.001" if element == "cu" else "0.005",
        "method": "4A-ICP" if element == "cu" else "FA30-AAS",
        "batch_id": batch,
        "certificate_no": f"LFN-2026-{batch}",
        "result_type": kind,
        "received_on": "2026-03-11",
        "reported_on": "2026-03-29" if kind == "original" else "2026-05-01",
    }


def _store_dir(tmp_path: Path) -> Path:
    _write(
        tmp_path,
        "collar",
        [
            {
                "hole_id": "H1",
                "x_mine": "0",
                "y_mine": "0",
                "z_rl": "1400",
                "max_depth": "10",
                "hole_type": "DD",
                "drilled_on": "2026-01-01",
            }
        ],
        ["hole_id", "x_mine", "y_mine", "z_rl", "max_depth", "hole_type", "drilled_on"],
    )
    _write(
        tmp_path,
        "survey",
        [{"hole_id": "H1", "depth": "0", "azimuth": "0", "dip": "-90"}],
        ["hole_id", "depth", "azimuth", "dip"],
    )
    _write(tmp_path, "lithology", [], ["hole_id", "from_m", "to_m", "lith_code", "weathering"])
    _write(
        tmp_path,
        "qc",
        [],
        [
            *("sample_id", "batch_id", "qc_type", "duplicate_type", "crm_id", "parent_sample_id"),
            *("preceding_sample_id", "cu_pct", "au_ppm"),
        ],
    )
    _write(tmp_path, "crm", [], ["crm_id", "cu_cert", "cu_sd", "au_cert", "au_sd"])
    _write(
        tmp_path,
        "sample",
        [
            {
                "sample_id": "S1",
                "hole_id": "H1",
                "from_m": "0",
                "to_m": "2",
                "sample_status": "ASSAYED",
            },
            {
                "sample_id": "S2",
                "hole_id": "H1",
                "from_m": "2",
                "to_m": "4",
                "sample_status": "ASSAYED",
            },
            {
                "sample_id": "NS-H1-4",
                "hole_id": "H1",
                "from_m": "4",
                "to_m": "6",
                "sample_status": "NS",
            },
        ],
        ["sample_id", "hole_id", "from_m", "to_m", "sample_status"],
    )
    dispatch = [
        {
            "sample_id": s,
            "batch_id": b,
            "laboratory": lab,
            "lab_method": m,
            "dispatched_on": "2026-03-08",
        }
        for s, b, lab, m in [
            ("S1", "B1", "LFN", "FA30-AAS / 4A-ICP"),
            ("S2", "B1", "LFN", "FA30-AAS / 4A-ICP"),
            ("S1", "R1", "LFN", "FA30-AAS / 4A-ICP"),
            ("S2", "U1", "UMP", "FA50-AAS / 4A-ICP"),
        ]
    ]
    _write(
        tmp_path,
        "dispatch",
        dispatch,
        ["sample_id", "batch_id", "laboratory", "lab_method", "dispatched_on"],
    )
    results = [
        _result("R1", "S1", "cu", "0.5000", "original", "B1"),
        _result("R2", "S1", "au", "<0.005", "original", "B1"),
        _result("R3", "S2", "cu", "-99", "original", "B1"),
        _result("R4", "S2", "au", "0.250", "original", "B1"),
        _result("R5", "S1", "cu", "0.4600", "reassay", "R1"),
        _result("R6", "S1", "au", "0.004", "reassay", "R1"),
        _result("R7", "S2", "cu", "0.6000", "umpire", "U1"),
    ]
    _write(tmp_path, "result", results, list(results[0]))
    return tmp_path


def test_the_flat_assays_are_the_original_results_with_the_flags_of_the_cell_syntax(
    tmp_path: Path,
) -> None:
    db = CsvDrillholeRepository(_store_dir(tmp_path)).load()
    by_id = {a.sample_id: a for a in db.assays}
    assert set(by_id) == {"S1", "S2", "NS-H1-4"}
    s1, s2, ns = by_id["S1"], by_id["S2"], by_id["NS-H1-4"]
    assert (s1.cu_pct, s1.cu_flag) == (0.5, ValueFlag.OK)  # the original, not the re-assay
    assert (s1.au_ppm, s1.au_flag) == (0.005, ValueFlag.BELOW_DETECTION)
    assert (s2.cu_pct, s2.cu_flag) == (None, ValueFlag.SENTINEL)
    assert (s1.batch_id, s1.certificate_no) == ("B1", "LFN-2026-B1")
    assert s1.lab_method == "FA30-AAS / 4A-ICP"
    assert (s1.cu_result_id, s1.au_result_id) == ("R1", "R2")
    assert (ns.sample_status, ns.batch_id, ns.cu_pct) == ("NS", "", None)


def test_the_store_records_are_available_to_the_domain(tmp_path: Path) -> None:
    db = CsvDrillholeRepository(_store_dir(tmp_path)).load()
    assert [s.sample_id for s in db.samples] == ["S1", "S2", "NS-H1-4"]
    assert len(db.dispatches) == 4
    kinds = {r.result_id: r.result_type for r in db.results}
    assert kinds["R5"] is ResultType.REASSAY
    assert kinds["R7"] is ResultType.UMPIRE
    r2 = next(r for r in db.results if r.result_id == "R2")
    assert (r2.value, r2.flag, r2.detection_limit) == (0.005, ValueFlag.BELOW_DETECTION, 0.005)
    assert (r2.unit, r2.method, r2.element) == ("ppm", "FA30-AAS", "au")
    d = next(x for x in db.dispatches if x.batch_id == "U1")
    assert (d.laboratory, d.lab_method) == ("UMP", "FA50-AAS / 4A-ICP")
    assert str(d.dispatched_on) == "2026-03-08"


def test_a_database_in_the_flat_layout_has_an_empty_store(tmp_path: Path) -> None:
    d = _store_dir(tmp_path)
    flat = pd.DataFrame(
        [
            {
                "sample_id": "S1",
                "hole_id": "H1",
                "from_m": "0",
                "to_m": "2",
                "cu_pct": "0.5",
                "au_ppm": "0.1",
                "batch_id": "B1",
            }
        ]
    )
    for name in ("sample", "dispatch", "result"):
        (d / f"{name}.csv").unlink()
    flat.to_csv(d / "assay.csv", index=False)
    db = CsvDrillholeRepository(d).load()
    assert len(db.assays) == 1
    assert db.samples == ()
    assert db.dispatches == ()
    assert db.results == ()
