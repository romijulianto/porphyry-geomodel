"""Least-squares 2D Helmert (four parameters) for the mine grid."""

import numpy as np
import pytest

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.helmert import ControlPoint, fit_helmert_2d

TRUE = MineGridTransform(10000.0, 20000.0, 270000.0, 9780000.0, 27.0, scale=1.00018)


def _points(noise_sd: float, seed: int = 1) -> list[ControlPoint]:
    rng = np.random.default_rng(seed)
    out = []
    for i, (x, y) in enumerate([(9200, 19300), (10800, 19250), (10900, 20800), (9150, 20850)]):
        e, n = TRUE.to_utm(float(x), float(y))
        out.append(
            ControlPoint(
                f"CP{i + 1}",
                float(x),
                float(y),
                float(e) + rng.normal(0, noise_sd),
                float(n) + rng.normal(0, noise_sd),
            )
        )
    return out


def test_noise_free_fit_recovers_the_parameters_exactly() -> None:
    fit = fit_helmert_2d(_points(0.0))
    assert fit.rotation_deg == pytest.approx(27.0, abs=1e-9)
    assert fit.scale == pytest.approx(1.00018, abs=1e-10)
    assert fit.rms_m < 1e-6
    assert fit.n_observations == 8
    assert fit.degrees_of_freedom == 4


def test_fit_with_survey_noise_has_centimetre_residuals() -> None:
    fit = fit_helmert_2d(_points(0.02))
    assert fit.rotation_deg == pytest.approx(27.0, abs=0.005)
    assert fit.scale == pytest.approx(1.00018, abs=3e-5)
    assert 0.0 < fit.rms_m < 0.05
    assert len(fit.residuals) == 4
    for r in fit.residuals:
        assert np.hypot(r.d_easting, r.d_northing) < 0.08


def test_fitted_transform_reproduces_the_control_points_within_the_rms() -> None:
    points = _points(0.02)
    fit = fit_helmert_2d(points)
    t = fit.to_transform(mine_e0=10000.0, mine_n0=20000.0, rl_offset=1000.0)
    for p in points:
        e, n = t.to_utm(p.mine_x, p.mine_y)
        assert np.hypot(e - p.utm_e, n - p.utm_n) < 0.1
    assert t.scale == fit.scale
    assert t.rotation_deg == fit.rotation_deg


def test_residuals_sum_to_zero_for_the_least_squares_solution() -> None:
    fit = fit_helmert_2d(_points(0.03, seed=7))
    assert sum(r.d_easting for r in fit.residuals) == pytest.approx(0.0, abs=1e-6)
    assert sum(r.d_northing for r in fit.residuals) == pytest.approx(0.0, abs=1e-6)


def test_three_points_are_the_minimum() -> None:
    assert fit_helmert_2d(_points(0.0)[:3]).degrees_of_freedom == 2
    with pytest.raises(ValueError, match="at least 3"):
        fit_helmert_2d(_points(0.0)[:2])


def test_collinear_control_is_rejected() -> None:
    line = [
        ControlPoint(f"C{i}", 100.0 * i, 50.0 * i, 1e5 + 100.0 * i, 9e6 + 50.0 * i)
        for i in range(4)
    ]
    with pytest.raises(ValueError, match="collinear"):
        fit_helmert_2d(line)


def _covariance_by_brute_force(points: list[ControlPoint], sigma0: float) -> np.ndarray:
    """Covariance of (a, b, tx, ty) from the full, uncentred design (an independent route)."""
    rows = []
    for p in points:
        rows.append([p.mine_x, p.mine_y, 1.0, 0.0])
    for p in points:
        rows.append([p.mine_y, -p.mine_x, 0.0, 1.0])
    a = np.array(rows)
    return np.asarray(sigma0**2 * np.linalg.inv(a.T @ a))


def test_scale_and_rotation_carry_standard_errors_from_the_adjustment() -> None:
    points = _points(0.01, seed=3)
    fit = fit_helmert_2d(points)
    cov = _covariance_by_brute_force(points, fit.sigma0_m or 0.0)
    t = np.radians(fit.rotation_deg)
    a, b = fit.scale * np.cos(t), fit.scale * np.sin(t)
    # s = hypot(a, b), t = atan2(b, a): first-order propagation through the Jacobian
    jac = np.array([[a / fit.scale, b / fit.scale], [-b / fit.scale**2, a / fit.scale**2]])
    st = jac @ cov[:2, :2] @ jac.T
    assert fit.scale_sd == pytest.approx(np.sqrt(st[0, 0]), rel=1e-9)
    assert fit.rotation_sd_deg == pytest.approx(np.degrees(np.sqrt(st[1, 1])), rel=1e-9)
    assert fit.scale_sd > 0.0


def test_noise_free_fit_has_zero_standard_errors() -> None:
    fit = fit_helmert_2d(_points(0.0))
    assert fit.scale_sd == pytest.approx(0.0, abs=1e-12)
    assert fit.rotation_sd_deg == pytest.approx(0.0, abs=1e-9)


def test_three_points_leave_two_degrees_of_freedom_for_the_standard_errors() -> None:
    fit = fit_helmert_2d(_points(0.01)[:3])
    assert fit.degrees_of_freedom == 2
    assert fit.scale_sd is not None
    assert fit.rotation_sd_deg is not None
