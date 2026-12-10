"""Variogram model: shapes, anisotropy, nugget handling and serialisation."""

import numpy as np
import pytest

from porphyry_geomodel.domain.variography import (
    Structure,
    VariogramModel,
    direction_vector,
    model_gamma_along,
)


def test_spherical_reaches_its_sill_at_the_range_and_nugget_only_applies_off_zero() -> None:
    m = VariogramModel(0.2, (Structure("spherical", 0.8, (50.0, 50.0, 50.0)),), 0.0)
    d = np.array([[0.0, 0.0, 0.0], [25.0, 0.0, 0.0], [50.0, 0.0, 0.0], [80.0, 0.0, 0.0]])
    g = m.variogram(d)
    assert g[0] == 0.0
    assert g[1] == pytest.approx(0.2 + 0.8 * (1.5 * 0.5 - 0.5 * 0.125))
    assert g[2] == pytest.approx(1.0)
    assert g[3] == pytest.approx(1.0)
    c = m.covariance(d)
    assert c[0] == pytest.approx(1.0)
    assert c[2] == pytest.approx(0.0)
    assert m.total_sill == pytest.approx(1.0)


def test_exponential_uses_the_practical_range() -> None:
    m = VariogramModel(0.0, (Structure("exponential", 1.0, (100.0, 100.0, 100.0)),), 0.0)
    assert m.structural_covariance(np.array([[100.0, 0, 0]]))[0] == pytest.approx(np.exp(-3.0))


def test_anisotropy_follows_the_azimuth() -> None:
    m = VariogramModel(0.0, (Structure("spherical", 1.0, (100.0, 20.0, 50.0)),), 315.0)
    along = direction_vector(315.0, 0.0)
    across = direction_vector(45.0, 0.0)
    g_along = model_gamma_along(m, along, np.array([40.0]))[0]
    g_across = model_gamma_along(m, across, np.array([40.0]))[0]
    assert g_along < g_across
    assert model_gamma_along(m, across, np.array([20.0]))[0] == pytest.approx(1.0)
    assert model_gamma_along(m, along, np.array([100.0]))[0] == pytest.approx(1.0)
    vertical = direction_vector(0.0, 90.0)
    assert model_gamma_along(m, vertical, np.array([50.0]))[0] == pytest.approx(1.0)


def test_nested_structures_add_and_effective_ranges_take_the_maximum() -> None:
    m = VariogramModel(
        0.1,
        (
            Structure("spherical", 0.3, (30.0, 20.0, 10.0)),
            Structure("exponential", 0.6, (80.0, 40.0, 70.0)),
        ),
        0.0,
    )
    assert m.structural_sill == pytest.approx(0.9)
    assert m.effective_ranges() == (80.0, 40.0, 70.0)


def test_round_trip_through_dict() -> None:
    m = VariogramModel(
        0.1,
        (Structure("spherical", 0.9, (50.0, 30.0, 20.0)),),
        315.0,
        "cu",
        "POR_HYP",
        "none",
        {"a": 1},
    )
    assert VariogramModel.from_dict(m.to_dict()) == m
    assert VariogramModel.from_dict(m.to_dict()).meta == {"a": 1}


def test_invalid_structures_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown structure"):
        Structure("gaussian", 1.0, (1.0, 1.0, 1.0))
    with pytest.raises(ValueError, match="ranges"):
        Structure("spherical", 1.0, (0.0, 1.0, 1.0))
    with pytest.raises(ValueError, match="sill"):
        Structure("spherical", -1.0, (1.0, 1.0, 1.0))
