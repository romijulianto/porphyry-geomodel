"""Spec 004 AC73: the fault is interpreted from broken core and the offset host contact."""

import numpy as np
import pytest

from porphyry_geomodel.domain.core_records import CoreRun
from porphyry_geomodel.domain.drillhole import LithologyInterval
from porphyry_geomodel.domain.fault_interpretation import (
    BrokenRun,
    FaultCriteria,
    broken_runs,
    fault_variants,
    interpret_fault,
    perturbed_fault,
)
from porphyry_geomodel.domain.structural import FaultSurface

TRUE = FaultSurface.from_dip((0.0, 0.0, 1000.0), 70.0, 45.0, 35.0)


def _plane_runs(n_holes: int, noise: float, seed: int = 0) -> list[BrokenRun]:
    """Runs scattered within a few metres of ``TRUE``, several per hole."""
    rng = np.random.default_rng(seed)
    n = np.array(TRUE.normal)
    u = np.cross(n, [0.0, 0.0, 1.0])
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    out = []
    for h in range(n_holes):
        a, b = rng.uniform(-300, 300), rng.uniform(-200, 200)
        for k in range(rng.integers(3, 12)):
            p = np.array(TRUE.point) + a * u + (b + 3.0 * k) * v + rng.normal(0, noise) * n
            out.append(BrokenRun(f"H{h}", 0.0, 3.0, (float(p[0]), float(p[1]), float(p[2]))))
    return out


def _host_picks(seed: int = 1) -> np.ndarray:
    """A gently dipping horizon, dropped by the throw on the hanging-wall side."""
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-400, 400, (80, 2))
    z = 1100.0 + 0.05 * xy[:, 0] - 0.02 * xy[:, 1]
    pts = np.column_stack([xy, z])
    pts[TRUE.signed_distance(pts) > 0, 2] -= TRUE.throw_m
    pts[:, 2] += rng.normal(0, 2.0, len(pts))
    return pts


def test_the_plane_and_throw_are_recovered_from_broken_core_and_the_offset_horizon() -> None:
    result = interpret_fault(_plane_runs(10, 3.0), _host_picks())
    assert result.accepted, result.reason
    assert result.surface is not None
    assert result.dip_deg == pytest.approx(70.0, abs=2.0)
    assert result.dip_azimuth_deg == pytest.approx(45.0, abs=3.0)
    assert result.throw_m == pytest.approx(35.0, abs=3.0)
    assert result.throw_se_m < 2.0
    assert result.rms_m < 5.0
    assert abs(float(TRUE.signed_distance(np.array(result.surface.point))[0])) < 5.0
    assert result.surface.normal[2] > 0  # toward the hanging wall


def test_a_stray_broken_run_is_rejected_and_every_hole_counts_once() -> None:
    runs = _plane_runs(8, 2.0)
    # one hole runs inside the fault zone for a long way: many runs, still one hole
    long = [
        BrokenRun("LONG", 0.0, 3.0, (float(x), float(-x), 1000.0 + 0.0))
        for x in np.linspace(-5, 5, 200)
    ]
    stray = [BrokenRun("STRAY", 0.0, 3.0, (500.0, -500.0, 700.0))]
    result = interpret_fault([*runs, *long, *stray], _host_picks())
    assert result.accepted, result.reason
    assert result.n_runs_used < result.n_runs  # the stray run is out
    assert result.dip_deg == pytest.approx(70.0, abs=3.0)


def test_too_few_holes_or_no_offset_rejects_the_interpretation() -> None:
    few = interpret_fault(_plane_runs(3, 2.0), _host_picks())
    assert not few.accepted
    assert few.surface is None
    assert "3 holes" in few.reason
    flat = _host_picks()
    flat[:, 2] = 1100.0 + 0.05 * flat[:, 0] - 0.02 * flat[:, 1]  # no step across the plane
    flat[:, 2] += np.random.default_rng(4).normal(0, 2.0, len(flat))
    none = interpret_fault(_plane_runs(10, 2.0), flat)
    assert not none.accepted
    assert "throw" in none.reason


def test_broken_runs_are_poor_core_in_fresh_rock_only() -> None:
    logs = [
        LithologyInterval("H", 0.0, 20.0, "AND", "LCH"),
        LithologyInterval("H", 20.0, 100.0, "AND", "HYP"),
    ]
    runs = [
        CoreRun("H", 3.0, 6.0, 40.0, 10.0),  # leached cap: broken for another reason
        CoreRun("H", 30.0, 33.0, 50.0, 10.0),  # fault rock
        CoreRun("H", 33.0, 36.0, 96.0, 80.0),  # fresh, sound
        CoreRun("H", 36.0, 39.0, 60.0, 50.0),  # poor recovery but RQD above the limit
        CoreRun("X", 0.0, 3.0, 10.0, 0.0),  # no log
    ]
    assert broken_runs(runs, logs, FaultCriteria()) == [("H", 30.0, 33.0)]


def test_perturbed_plane_is_seeded_and_shifted_by_the_stated_amounts() -> None:
    a, shifts = perturbed_fault((0.0, 0.0, 1000.0), 70.0, 45.0, 35.0, (10.0, 25.0, 15.0), 7)
    b, again = perturbed_fault((0.0, 0.0, 1000.0), 70.0, 45.0, 35.0, (10.0, 25.0, 15.0), 7)
    assert a == b
    assert shifts == again
    assert [abs(s) for s in shifts] == [10.0, 25.0, 15.0]
    assert np.degrees(np.arccos(a.normal[2])) == pytest.approx(70.0 + shifts[0])
    assert a.throw_m == pytest.approx(35.0 + shifts[2])
    assert float(TRUE.signed_distance(np.array(a.point))[0]) == pytest.approx(shifts[1], abs=1e-6)


def test_sensitivity_variants_shift_one_parameter_at_a_time() -> None:
    variants = fault_variants(TRUE, (10.0, 25.0, 15.0))
    assert list(variants) == [
        "interpreted", "dip -10 deg", "position -25 m", "throw -15 m",
        "dip +10 deg", "position +25 m", "throw +15 m", "no fault",
    ]  # fmt: skip
    assert variants["no fault"] is None
    plus = variants["position +25 m"]
    assert plus is not None
    assert float(TRUE.signed_distance(np.array(plus.point))[0]) == pytest.approx(25.0)
    steep = variants["dip +10 deg"]
    assert steep is not None
    assert np.degrees(np.arccos(steep.normal[2])) == pytest.approx(80.0)
    assert variants["throw -15 m"].throw_m == pytest.approx(20.0)  # type: ignore[union-attr]
