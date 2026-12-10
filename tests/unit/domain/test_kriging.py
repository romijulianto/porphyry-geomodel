"""Ordinary kriging against hand-solved systems, exactness and invariances."""

import numpy as np
import pytest

from porphyry_geomodel.domain.kriging import (
    block_variance,
    discretisation_offsets,
    krige_batch,
)
from porphyry_geomodel.domain.variography import Structure, VariogramModel

POINT = np.zeros((1, 3))


def sph(h: float, a: float) -> float:
    """Unit-sill spherical covariance computed independently of the code under test."""
    r = h / a
    return 1.0 - 1.5 * r + 0.5 * r**3 if r < 1 else 0.0


def isotropic(sill: float = 1.0, a: float = 10.0, nugget: float = 0.0) -> VariogramModel:
    return VariogramModel(nugget, (Structure("spherical", sill, (a, a, a)),), azimuth_deg=0.0)


def test_two_samples_match_the_hand_solved_system() -> None:
    # target at the origin, samples 3 m east and 4 m west, spherical sill 1 range 10
    model = isotropic()
    xyz = np.array([[[3.0, 0, 0], [-4.0, 0, 0]]])
    values = np.array([[2.0, 5.0]])
    out = krige_batch(model, POINT, xyz, values, np.ones((1, 2), bool), POINT, 1.0)
    c12, c1, c2 = sph(7, 10), sph(3, 10), sph(4, 10)
    # [1 c12; c12 1] w + m = [c1 c2], w1 + w2 = 1
    w1 = 0.5 + (c1 - c2) / (2 * (1 - c12))
    w2 = 1 - w1
    m = c1 - w1 - c12 * w2
    assert out.weights[0] == pytest.approx([w1, w2], abs=1e-9)
    assert out.estimate[0] == pytest.approx(w1 * 2 + w2 * 5, abs=1e-9)
    assert out.lagrange[0] == pytest.approx(m, abs=1e-9)
    assert out.variance[0] == pytest.approx(1.0 - (w1 * c1 + w2 * c2) - m, abs=1e-9)


def test_three_samples_match_numpy_solution_of_the_explicit_system() -> None:
    model = isotropic(sill=2.0, a=25.0, nugget=0.3)
    pts = np.array([[5.0, 2, 0], [-8.0, 3, 1], [1.0, -9, -2]])
    c = np.array(
        [[2.0 * sph(np.linalg.norm(p - q), 25.0) for q in pts] for p in pts]
    ) + 0.3 * np.eye(3)
    rhs = np.array([2.0 * sph(float(np.linalg.norm(p)), 25.0) for p in pts])
    a = np.zeros((4, 4))
    a[:3, :3], a[:3, 3], a[3, :3] = c, 1, 1
    sol = np.linalg.solve(a, np.r_[rhs, 1.0])
    out = krige_batch(
        model, POINT, pts[None], np.array([[1.0, 2.0, 4.0]]), np.ones((1, 3), bool), POINT, 2.0
    )
    assert out.weights[0] == pytest.approx(sol[:3], abs=1e-8)
    assert out.lagrange[0] == pytest.approx(sol[3], abs=1e-8)
    assert out.variance[0] == pytest.approx(2.0 - sol[:3] @ rhs - sol[3], abs=1e-8)


def test_exact_interpolation_at_a_data_point_without_nugget() -> None:
    model = isotropic()
    pts = np.array([[[0.0, 0, 0], [6.0, 0, 0], [0, 7.0, 0], [0, 0, 5.0]]])
    out = krige_batch(
        model, POINT, pts, np.array([[3.0, 9.0, 1.0, 4.0]]), np.ones((1, 4), bool), POINT, 1.0
    )
    assert out.estimate[0] == pytest.approx(3.0, abs=1e-6)
    assert out.variance[0] == pytest.approx(0.0, abs=1e-6)
    assert out.weights[0] == pytest.approx([1, 0, 0, 0], abs=1e-6)


def test_weights_sum_to_one_and_padding_gets_zero_weight() -> None:
    model = isotropic()
    xyz = np.array([[[3.0, 1, 0], [-4.0, 2, 0], [99.0, 99, 99]]])
    valid = np.array([[True, True, False]])
    out = krige_batch(model, POINT, xyz, np.array([[1.0, 2.0, 1e6]]), valid, POINT, 1.0)
    assert out.weights[0].sum() == pytest.approx(1.0)
    assert out.weights[0, 2] == 0.0
    assert out.estimate[0] < 10  # the padded value never enters
    # the padded result equals the result without the padding column
    ref = krige_batch(
        model, POINT, xyz[:, :2], np.array([[1.0, 2.0]]), np.ones((1, 2), bool), POINT, 1.0
    )
    assert out.estimate[0] == pytest.approx(ref.estimate[0])
    assert out.variance[0] == pytest.approx(ref.variance[0])


def test_blocks_without_samples_are_nan() -> None:
    out = krige_batch(
        isotropic(),
        POINT,
        np.zeros((1, 3, 3)),
        np.zeros((1, 3)),
        np.zeros((1, 3), bool),
        POINT,
        1.0,
    )
    assert np.isnan(out.estimate[0])
    assert np.isnan(out.variance[0])


def test_symmetry_and_translation_invariance() -> None:
    model = isotropic(a=30.0, nugget=0.1)
    pts = np.array([[[10.0, 5, 2], [-7.0, 8, -3], [3.0, -12, 4], [-9.0, -6, 1]]])
    vals = np.array([[1.0, 3.0, 2.0, 5.0]])
    valid = np.ones((1, 4), bool)
    a = krige_batch(model, POINT, pts, vals, valid, POINT, 1.1)
    mirrored = krige_batch(model, POINT, -pts, vals, valid, POINT, 1.1)
    shifted = krige_batch(model, POINT + 1000.0, pts + 1000.0, vals, valid, POINT, 1.1)
    perm = krige_batch(model, POINT, pts[:, ::-1], vals[:, ::-1], valid, POINT, 1.1)
    for other in (mirrored, shifted, perm):
        assert other.estimate[0] == pytest.approx(a.estimate[0], abs=1e-8)
        assert other.variance[0] == pytest.approx(a.variance[0], abs=1e-8)


def test_constant_field_is_reproduced_with_zero_variance_effect_on_estimate() -> None:
    out = krige_batch(
        isotropic(a=20.0, nugget=0.2), POINT, np.array([[[5.0, 0, 0], [-6.0, 4, 1], [2.0, -8, -2]]]),
        np.full((1, 3), 7.5), np.ones((1, 3), bool), POINT, 1.0,
    )  # fmt: skip
    assert out.estimate[0] == pytest.approx(7.5)


def test_anisotropy_makes_a_sample_along_the_long_axis_weigh_more() -> None:
    model = VariogramModel(0.0, (Structure("spherical", 1.0, (60.0, 15.0, 15.0)),), azimuth_deg=0.0)
    # major axis is north (azimuth 0): equal distances north and east
    xyz = np.array([[[0.0, 10.0, 0], [10.0, 0.0, 0], [-20.0, -20, 0]]])
    out = krige_batch(
        model, POINT, xyz, np.array([[1.0, 2.0, 3.0]]), np.ones((1, 3), bool), POINT, 1.0
    )
    assert out.weights[0, 0] > out.weights[0, 1]


def test_block_variance_is_below_point_variance_and_slope_is_in_range() -> None:
    model = isotropic(a=30.0, nugget=0.2)
    off = discretisation_offsets((10.0, 10.0, 10.0), (3, 3, 3))
    assert off.shape == (27, 3)
    assert off.mean(axis=0) == pytest.approx([0, 0, 0], abs=1e-12)
    bv = block_variance(model, off)
    assert 0.0 < bv < model.structural_sill
    pts = np.array([[[12.0, 3, 0], [-10.0, 8, 2], [4.0, -15, -3], [-7.0, -9, 5]]])
    out = krige_batch(
        model, POINT, pts, np.array([[1.0, 2.0, 3.0, 2.0]]), np.ones((1, 4), bool), off, bv
    )
    assert 0.0 < out.slope[0] <= 1.0
    assert out.variance[0] >= 0.0


def test_slope_of_regression_follows_the_published_formula() -> None:
    model = isotropic(a=30.0)
    off = discretisation_offsets((10.0, 10.0, 10.0), (2, 2, 2))
    bv = block_variance(model, off)
    pts = np.array([[[12.0, 3, 0], [-10.0, 8, 2], [4.0, -15, -3]]])
    out = krige_batch(
        model, POINT, pts, np.array([[1.0, 2.0, 3.0]]), np.ones((1, 3), bool), off, bv
    )
    kv, mu = out.variance[0], abs(out.lagrange[0])
    assert out.slope[0] == pytest.approx((bv - kv + mu) / (bv - kv + 2 * mu))


def test_discretisation_offsets_validation() -> None:
    off = discretisation_offsets((10.0, 20.0, 4.0), (2, 2, 1))
    assert off.shape == (4, 3)
    assert np.abs(off[:, 0]).max() == pytest.approx(2.5)
    assert np.abs(off[:, 2]).max() == 0.0
