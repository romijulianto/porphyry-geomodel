"""Spec 005 AC85: the constrained and unconstrained shells side by side in the report files."""

import csv
from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.application.pit_constraints import CONSTRAINED, UNCONSTRAINED
from porphyry_geomodel.infrastructure.estimation.pit_shell_writer import (
    pit_shell_section,
    write_pit_shells,
)
from porphyry_geomodel.infrastructure.estimation.writers import FileResourceWriter
from tests.unit.application.test_pit_constraint_report import (
    COLUMN_2,
    COLUMN_4,
    NONE,
    _report,
)

MASKS = {"permit": COLUMN_4, "protection_forest": COLUMN_2, "river": NONE}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_the_shells_and_the_losses_are_written_as_tables_and_masks(tmp_path: Path) -> None:
    _, result = _report(MASKS)
    shells = result.shells  # type: ignore[attr-defined]
    write_pit_shells(tmp_path, shells)

    rows = _rows(tmp_path / "pit_shells.csv")
    assert [r["shell_id"] for r in rows] == [s.shell_id for s in shells.shells]
    assert rows[0]["shell_id"] == UNCONSTRAINED
    assert rows[-1]["shell_id"] == CONSTRAINED
    assert rows[-1]["applied"] == "permit;protection_forest;river"
    assert float(rows[0]["ore_tonnes"]) == pytest.approx(shells.unconstrained.ore_tonnes, rel=1e-6)
    assert float(rows[-1]["cu_t"]) == pytest.approx(shells.constrained.cu_t, rel=1e-6)

    losses = _rows(tmp_path / "pit_constraint_losses.csv")
    assert [(r["step"], r["constraint"]) for r in losses] == [
        ("alone", "permit"),
        ("alone", "protection_forest"),
        ("alone", "river"),
        ("cumulative", "permit"),
        ("cumulative", "protection_forest"),
        ("cumulative", "river"),
    ]
    assert [r["order"] for r in losses[3:]] == ["1", "2", "3"]
    cumulative = sum(float(r["ore_tonnes"]) for r in losses[3:])
    lost = shells.unconstrained.ore_tonnes - shells.constrained.ore_tonnes
    assert cumulative == pytest.approx(lost, rel=1e-6)

    with np.load(tmp_path / "pit_shells.npz") as npz:
        assert tuple(npz["shape"]) == shells.grid.shape
        assert tuple(npz["size"]) == shells.grid.size
        assert tuple(npz["origin"]) == shells.grid.origin
        assert np.array_equal(npz["ground"], shells.grid.ground)
        assert np.array_equal(npz[UNCONSTRAINED], shells.unconstrained.cells)
        assert np.array_equal(npz[CONSTRAINED], shells.constrained.cells)


def test_the_report_section_states_the_order_and_both_shells() -> None:
    _, result = _report(MASKS)
    text = "\n".join(pit_shell_section(result.shells))  # type: ignore[attr-defined]
    assert "applied in this order: Permit, Protection Forest, River" in text
    assert "| Unconstrained |" in text
    assert "| Constrained |" in text
    assert "| Permit | alone |" in text
    assert "| Protection Forest | cumulative |" in text
    assert "not a mine plan" in text


def test_without_constraints_the_section_says_the_shell_is_unconstrained() -> None:
    _, result = _report({})
    text = " ".join(pit_shell_section(result.shells))  # type: ignore[attr-defined]
    assert "No surface constraint is configured" in text


def test_the_resource_report_carries_the_section_and_the_labels(tmp_path: Path) -> None:
    _, result = _report(MASKS)
    FileResourceWriter(tmp_path).write(result)  # type: ignore[arg-type]
    report = (tmp_path / "resource_report.md").read_text(encoding="utf-8")
    assert (
        "inside the illustrative pit shell, constrained by the permit and the land status,"
        in report
    )
    assert "### 1.3 Pit shells: unconstrained and constrained" in report
    assert "not JORC" in report or "under the JORC Code" in report
    assert "no Competent Person" in report
    assert (tmp_path / "pit_shells.csv").exists()
    assert (tmp_path / "pit_constraint_losses.csv").exists()
    assert (tmp_path / "pit_shells.npz").exists()


def test_a_shell_with_ore_keeps_the_statement_and_adds_the_comparison(tmp_path: Path) -> None:
    _, result = _report({"permit": COLUMN_4})
    FileResourceWriter(tmp_path).write(result)  # type: ignore[arg-type]
    report = (tmp_path / "resource_report.md").read_text(encoding="utf-8")
    statement = report.index("| Metallurgical domain | Class |")
    section = report.index("### 1.3 Pit shells: unconstrained and constrained")
    assert statement < section < report.index("## 2. Unconstrained sensitivity")
    assert "Constrained pit shell: " in report
