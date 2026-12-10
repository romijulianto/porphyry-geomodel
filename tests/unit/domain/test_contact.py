"""Grade profile across a domain contact and the hard or soft boundary it supports."""

import numpy as np
import pytest

from porphyry_geomodel.domain.contact import (
    ContactProfile,
    choose_boundary,
    contact_distances,
    contact_profile,
)


def test_contact_distance_is_signed_along_the_hole_and_nan_without_contact() -> None:
    holes = np.array([0, 0, 0, 0, 1, 1])
    along = np.array([2.0, 6.0, 10.0, 14.0, 2.0, 6.0])
    side_b = np.array([False, False, True, True, False, False])
    d = contact_distances(holes, along, side_b)
    assert d[:4].tolist() == [-6.0, -2.0, 2.0, 6.0]  # contact at 8 m
    assert np.isnan(d[4:]).all()


def ramp(jump: float) -> tuple[np.ndarray, np.ndarray]:
    d = np.repeat(np.arange(-98.0, 100.0, 4.0), 20)
    grade = 0.3 - 0.002 * d + np.where(d > 0, -jump, 0.0)
    return d, grade


def test_a_gradational_contact_gives_a_soft_boundary_with_a_sharing_distance() -> None:
    d, grade = ramp(0.0)
    profile = contact_profile(d, grade, bin_m=8.0, max_m=80.0)
    choice = choose_boundary(profile, jump_ratio=0.5)
    assert choice.kind == "soft"
    assert 16.0 <= choice.distance_m <= 80.0
    assert abs(choice.jump) < 0.5 * abs(choice.contrast)


def test_a_sharp_contact_gives_a_hard_boundary() -> None:
    d, grade = ramp(0.6)
    profile = contact_profile(d, grade, bin_m=8.0, max_m=80.0)
    choice = choose_boundary(profile, jump_ratio=0.5)
    assert choice.kind == "hard"
    assert choice.distance_m == 0.0
    assert choice.jump == pytest.approx(-0.6 - 0.016, abs=0.02)


def test_without_crossing_holes_the_boundary_stays_hard() -> None:
    profile = contact_profile(np.full(5, np.nan), np.ones(5), bin_m=8.0, max_m=80.0)
    choice = choose_boundary(profile)
    assert choice.kind == "hard"
    assert "too few holes" in choice.reason


def test_a_gradational_step_that_would_share_nothing_is_a_hard_boundary() -> None:
    # the step is under half the contrast, but next to the contact domain A already sits
    # closer to its own far mean than to the contact mean: no bin qualifies for sharing
    edges = np.arange(-80.0, 80.0 + 4.0, 8.0)
    side_a = np.linspace(0.38, 0.306, 10)
    side_b = np.linspace(0.195, 0.059, 10)
    profile = ContactProfile(
        edges, np.concatenate([side_a, side_b]), np.full(20, 80, np.int64), 0.355, 0.071
    )
    choice = choose_boundary(profile, jump_ratio=0.5)
    assert abs(choice.jump) < 0.5 * abs(choice.contrast)
    assert choice.kind == "hard"
    assert choice.distance_m == 0.0
    assert "no samples" in choice.reason
