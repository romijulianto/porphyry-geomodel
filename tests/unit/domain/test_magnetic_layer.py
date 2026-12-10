"""Induced total-field anomaly of a susceptible layer, in nT, scaled by the inducing field.

The reference result is the field of magnetic surface charge: a layer magnetised vertically
by ``M = chi F / mu0`` carries a charge ``sigma = M`` on its top face and ``-M`` on its base. A
charge sheet ``sigma0 cos(k x)`` at depth ``h`` gives ``Bz = mu0 sigma0 / 2 exp(-k h) cos(k x)``
above it, so the layer gives ``dT = chi F / 2 exp(-k h) (1 - exp(-k t)) cos(k x)`` at the pole.
"""

import math

import numpy as np
import pytest

from porphyry_geomodel.domain.geomagnetic import FieldValue
from porphyry_geomodel.domain.magnetics import induced_layer_tmi

CELL = 10.0
N = 128  # one wavelength of the test pattern spans the grid exactly: no edge effect


def _sinusoid(chi0: float) -> tuple[np.ndarray, float, np.ndarray]:
    x = np.arange(N) * CELL
    k = 2.0 * math.pi / (N * CELL)
    row = chi0 * np.cos(k * x)
    return np.tile(row, (N, 1)), k, np.cos(k * x)


def test_a_sinusoidal_layer_at_the_pole_matches_the_charge_sheet_formula() -> None:
    chi, k, shape = _sinusoid(0.01)
    field = FieldValue(0.0, 90.0, 50_000.0)
    depth, thickness = 60.0, 200.0
    out = induced_layer_tmi(chi, CELL, depth, thickness, field, pad_fraction=0.0)
    expected = 0.5 * 0.01 * 50_000.0 * math.exp(-k * depth) * (1 - math.exp(-k * thickness))
    np.testing.assert_allclose(out[N // 2], expected * shape, atol=1e-9 * expected)


def test_the_anomaly_scales_with_the_total_field_and_the_susceptibility() -> None:
    chi, _, _ = _sinusoid(0.01)
    a = induced_layer_tmi(chi, CELL, 60.0, 200.0, FieldValue(0.2, -19.0, 42_000.0))
    b = induced_layer_tmi(2 * chi, CELL, 60.0, 200.0, FieldValue(0.2, -19.0, 21_000.0))
    np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-12)


def test_the_inclination_shapes_the_anomaly_through_theta_squared() -> None:
    # a north-south sinusoid (varying with y only) at declination 0: Theta = sin I + i cos I ky/|k|
    chi, k, _ = _sinusoid(0.01)
    chi = chi.T.copy()  # varies down the rows (north-south)
    field = FieldValue(0.0, -19.0, 42_000.0)
    out = induced_layer_tmi(chi, CELL, 60.0, 200.0, field, pad_fraction=0.0)
    amplitude = 0.5 * 0.01 * 42_000.0 * math.exp(-k * 60.0) * (1 - math.exp(-k * 200.0))
    # |Theta|^2 = sin^2 I + cos^2 I = 1 for a wave along the field's horizontal direction
    assert np.abs(out[:, 0]).max() == pytest.approx(amplitude, rel=1e-3)


def test_a_layer_without_susceptibility_contrast_has_no_anomaly() -> None:
    uniform = np.full((32, 32), 0.05)
    out = induced_layer_tmi(uniform, CELL, 60.0, 200.0, FieldValue(0, -19, 42e3), pad_fraction=0.0)
    np.testing.assert_allclose(out, 0.0, atol=1e-9)
