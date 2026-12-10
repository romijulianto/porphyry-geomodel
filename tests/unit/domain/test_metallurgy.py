"""Metallurgical domains and copper recovery from sequential copper (spec 004 AC72)."""

import numpy as np
import pytest

from porphyry_geomodel.domain.metallurgy import (
    PRIMARY,
    SECONDARY,
    SOLUBLE,
    SpeciesRecovery,
    copper_class,
    flotation_recovery,
    interpolate_ratios,
)


def test_copper_class_follows_the_dominant_copper_species() -> None:
    f_as = np.array([0.0, 0.10, 0.60, 0.45, 0.05])
    f_cn = np.array([0.0, 0.65, 0.10, 0.40, 0.30])
    got = copper_class(f_as, f_cn, SpeciesRecovery())
    # acid-soluble half or more: oxide copper; otherwise cyanide-soluble beats residual or not
    # 0.45 acid-soluble, 0.40 cyanide-soluble, 0.15 residual: secondary dominates the sulphides
    assert got.tolist() == [PRIMARY, SECONDARY, SOLUBLE, SECONDARY, PRIMARY]
    assert copper_class(np.array([0.5]), np.array([0.0]), SpeciesRecovery())[0] == SOLUBLE


def test_flotation_recovery_weights_each_species_and_drops_oxide_copper() -> None:
    rec = SpeciesRecovery(primary_cu=0.88, secondary_cu=0.80, soluble_cu=0.0)
    f_as = np.array([0.0, 0.08, 0.65])
    f_cn = np.array([0.0, 0.64, 0.05])
    cu, au = flotation_recovery(f_as, f_cn, rec)
    assert cu[0] == pytest.approx(0.88)  # all residual copper: the primary recovery
    assert cu[1] == pytest.approx(0.08 * 0.0 + 0.64 * 0.80 + 0.28 * 0.88)
    assert cu[2] == 0.0  # oxide copper has no route in a flotation plant
    assert au.tolist() == [rec.primary_au, rec.secondary_au, 0.0]


def test_ratios_are_interpolated_near_samples_and_fall_back_to_the_domain_mean() -> None:
    samples = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [20.0, 0.0, 0.0]])
    ratios = np.array([[0.1, 0.6], [0.2, 0.5], [0.3, 0.4]])
    targets = np.array([[10.0, 0.0, 0.0], [500.0, 0.0, 0.0]])
    out, interpolated = interpolate_ratios(
        samples, ratios, targets, radius_m=50.0, max_samples=8, min_samples=2
    )
    assert interpolated.tolist() == [True, False]
    assert out[0] == pytest.approx([0.2, 0.5], abs=0.03)  # inverse distance, the centre dominates
    assert out[1] == pytest.approx(ratios.mean(axis=0))  # too far: the domain mean
    with pytest.raises(ValueError, match="no samples"):
        interpolate_ratios(np.zeros((0, 3)), np.zeros((0, 2)), targets, 50.0, 8, 2)
