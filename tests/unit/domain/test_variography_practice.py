"""Variography practice: rotation with plunge, downhole variogram, nugget, fit acceptance."""

import numpy as np
import pytest

from porphyry_geomodel.domain.variography import (
    ExperimentalVariogram,
    FitCriteria,
    Structure,
    VariogramModel,
    assess_fit,
    continuity,
    direction_vector,
    downhole_correlogram,
    extent_along,
    measurement_nugget,
    model_gamma_along,
    nugget_from_downhole,
    relative_error_variance,
    rotation_axes,
)


def test_rotation_axes_are_orthonormal_and_follow_azimuth_plunge_and_rotation() -> None:
    for az, pl, rot in ((315.0, 0.0, 0.0), (30.0, 60.0, 20.0), (150.0, 90.0, 0.0)):
        a = rotation_axes(az, pl, rot)
        assert a @ a.T == pytest.approx(np.eye(3), abs=1e-12)
        assert a[0] == pytest.approx(direction_vector(az, pl), abs=1e-12)
    flat = rotation_axes(315.0, 0.0, 0.0)
    assert flat[1] == pytest.approx(direction_vector(45.0, 0.0), abs=1e-12)  # horizontal across
    assert flat[2] == pytest.approx([0.0, 0.0, 1.0], abs=1e-12)
    steep = rotation_axes(315.0, 90.0, 0.0)
    assert steep[0] == pytest.approx([0.0, 0.0, -1.0], abs=1e-12)  # major axis vertical
    assert abs(steep[2] @ direction_vector(315.0, 0.0)) == pytest.approx(1.0)
    turned = rotation_axes(0.0, 0.0, 90.0)  # rotation about the major axis swaps the others
    assert abs(turned[1][2]) == pytest.approx(1.0)


def test_rotation_axes_are_computed_once_per_orientation_and_read_only() -> None:
    # a variogram fit evaluates the model thousands of times in one orientation
    a = rotation_axes(315.0, 45.0, 90.0)
    assert rotation_axes(315, 45, 90) is a
    assert not a.flags.writeable
    m = VariogramModel(0.1, (Structure("spherical", 0.9, (200.0, 100.0, 50.0)),), 315.0, "cu")
    assert m.axes() is rotation_axes(315.0, 0.0, 0.0)


def test_a_plunging_model_is_longest_along_its_plunge() -> None:
    m = VariogramModel(
        0.0, (Structure("spherical", 1.0, (200.0, 50.0, 50.0)),), 315.0, plunge_deg=70.0
    )
    lag = np.array([100.0])
    along = model_gamma_along(m, direction_vector(315.0, 70.0), lag)[0]
    horizontal = model_gamma_along(m, direction_vector(315.0, 0.0), lag)[0]
    assert along < horizontal
    assert VariogramModel.from_dict(m.to_dict()) == m
    assert m.to_dict()["plunge_deg"] == 70.0


def test_downhole_correlogram_pairs_only_within_holes_by_along_hole_distance() -> None:
    hole = np.array([0, 0, 0, 1, 1])
    along = np.array([2.0, 6.0, 10.0, 2.0, 6.0])
    values = np.array([1.0, 3.0, 2.0, 10.0, 11.0])
    e = downhole_correlogram(hole, along, values, lag=4.0, n_lags=3)
    assert e.direction == "downhole"
    assert list(e.lags) == [4.0, 8.0, 12.0]
    assert list(e.pairs) == [3, 1, 0]
    # lag 4 pairs: (1, 3), (3, 2), (10, 11); never (2, 10) across holes
    head, tail = np.array([1.0, 3.0, 10.0]), np.array([3.0, 2.0, 11.0])
    assert e.gamma[0] == pytest.approx(1.0 - np.corrcoef(head, tail)[0, 1])
    assert np.isnan(e.gamma[1])  # one pair carries no correlation
    assert np.isnan(e.gamma[2])


def test_nugget_is_the_downhole_intercept_and_never_negative_or_above_the_first_lag() -> None:
    lags = np.array([4.0, 8.0, 12.0, 16.0])
    e = ExperimentalVariogram("downhole", lags, 0.1 + 0.01 * lags, np.full(4, 100))
    assert nugget_from_downhole(e, n_first=3) == pytest.approx(0.1)
    steep = ExperimentalVariogram("downhole", lags, 0.1 * lags, np.full(4, 100))
    assert nugget_from_downhole(steep) == pytest.approx(0.0, abs=1e-12)
    steeper = ExperimentalVariogram("downhole", lags, 0.1 * lags - 0.05, np.full(4, 100))
    assert nugget_from_downhole(steeper) == 0.0
    flat = ExperimentalVariogram("downhole", lags, np.array([0.5, 0.3, 0.2, 0.2]), np.full(4, 9))
    assert nugget_from_downhole(flat, min_pairs=10) is None
    falling = ExperimentalVariogram(
        "downhole", lags, np.array([0.5, 0.4, 0.3, 0.3]), np.full(4, 50)
    )
    assert nugget_from_downhole(falling) == pytest.approx(0.5)


def test_duplicate_precision_gives_a_measurement_nugget() -> None:
    a = np.array([1.0, 2.0, 4.0])
    b = a * np.exp(np.array([0.1, -0.1, 0.0]))
    rv = relative_error_variance(a, b)
    rel = (a - b) / (0.5 * (a + b))
    assert rv == pytest.approx(float(np.mean(rel**2)) / 2)
    values = np.array([0.2, 0.4, 0.6])
    # two samples per composite halve the error variance of a single sample
    assert measurement_nugget(rv, values, 2.0) == pytest.approx(rv * np.mean(values**2) / 2.0)
    assert relative_error_variance(np.zeros(0), np.zeros(0)) == 0.0


def test_extent_and_continuity() -> None:
    xyz = np.array([[0.0, 0, 0], [100.0, 0, 0], [50.0, 0, -30.0]])
    assert extent_along(xyz, direction_vector(90.0, 0.0)) == pytest.approx(100.0)
    assert extent_along(xyz, direction_vector(0.0, 90.0)) == pytest.approx(30.0)
    lags = np.array([20.0, 40.0, 60.0, 80.0])
    smooth = ExperimentalVariogram("a", lags, np.array([0.2, 0.4, 0.6, 0.8]), np.full(4, 50))
    rough = ExperimentalVariogram("b", lags, np.array([0.6, 0.9, 1.0, 1.0]), np.full(4, 50))
    assert continuity(smooth, 60.0) < continuity(rough, 60.0)
    assert continuity(smooth, 60.0) == pytest.approx(0.4)
    empty = ExperimentalVariogram("c", lags, np.full(4, np.nan), np.zeros(4))
    assert np.isnan(continuity(empty, 60.0))


def test_fit_assessment_checks_sill_misfit_and_ranges_at_bounds() -> None:
    model = VariogramModel(0.1, (Structure("spherical", 0.9, (100.0, 60.0, 40.0)),), 0.0)
    dirs = [direction_vector(0.0, 0.0), direction_vector(90.0, 0.0), direction_vector(0.0, 90.0)]
    exps = []
    for name, d in zip(("major", "semi-major", "minor"), dirs, strict=True):
        lags = np.array([10.0, 20.0, 30.0, 40.0])
        exps.append(
            ExperimentalVariogram(name, lags, model_gamma_along(model, d, lags), np.full(4, 50))
        )
    good = assess_fit(model, tuple(exps), dirs, (300.0, 300.0, 300.0), FitCriteria())
    assert good.passed
    assert max(good.misfit) == pytest.approx(0.0, abs=1e-12)
    at_bound = assess_fit(model, tuple(exps), dirs, (300.0, 61.0, 300.0), FitCriteria())
    assert not at_bound.passed
    assert not at_bound.ranges_inside
    low = VariogramModel(0.1, (Structure("spherical", 0.5, (100.0, 60.0, 40.0)),), 0.0)
    poor = assess_fit(low, tuple(exps), dirs, (300.0, 300.0, 300.0), FitCriteria())
    assert not poor.sill_ok
    assert max(poor.misfit) > 0.1
    assert not poor.passed
    assert "sill" in poor.summary()


def test_mean_hole_direction_and_thickness_of_a_sheet() -> None:
    from porphyry_geomodel.domain.variography import hole_geometry

    # two holes dipping 60 degrees towards N090 through a 20 m thick flat sheet
    d = direction_vector(90.0, 60.0)
    along = np.arange(2.0, 24.0, 4.0)
    xyz = np.vstack([np.array([0.0, y, 100.0]) + along[:, None] * d for y in (0.0, 50.0)])
    hole = np.repeat([0, 1], along.size)
    geo = hole_geometry(hole, np.tile(along, 2), xyz, np.full(xyz.shape[0], 4.0))
    assert geo.direction == pytest.approx(d, abs=1e-9)
    assert geo.vertical_thickness_p50 == pytest.approx(
        (along[-1] - along[0] + 4.0) * np.sin(np.radians(60))
    )
    assert geo.along_hole_p50 == pytest.approx(along[-1] - along[0] + 4.0)


def test_directional_correlogram_is_one_minus_the_lag_correlation() -> None:
    from porphyry_geomodel.domain.variography import directional_correlogram

    rng = np.random.default_rng(0)
    head = rng.normal(size=400)
    tail = 0.6 * head + 0.8 * rng.normal(size=400)  # correlation 0.6 at 10 m east
    vec = np.tile([10.0, 0.0, 0.0], (400, 1))
    far_head, far_tail = rng.normal(size=400), rng.normal(size=400)  # 30 m north: independent
    vectors = np.vstack([vec, np.tile([0.0, -30.0, 0.0], (400, 1))])  # sign must not matter
    e_east = directional_correlogram(
        vectors,
        np.concatenate([head, far_head]),
        np.concatenate([tail, far_tail]),
        direction_vector(90.0, 0.0),
        lag=10.0,
        n_lags=3,
        tolerance_deg=22.5,
        bandwidth_m=5.0,
    )
    assert e_east.pairs[0] == 400
    assert e_east.pairs[2] == 0
    assert e_east.gamma[0] == pytest.approx(1.0 - np.corrcoef(head, tail)[0, 1])
    e_north = directional_correlogram(
        vectors,
        np.concatenate([head, far_head]),
        np.concatenate([tail, far_tail]),
        direction_vector(0.0, 0.0),
        lag=10.0,
        n_lags=3,
        tolerance_deg=22.5,
        bandwidth_m=5.0,
    )
    assert e_north.pairs[2] == 400
    assert e_north.gamma[2] == pytest.approx(1.0 - np.corrcoef(far_head, far_tail)[0, 1])


def test_stationary_window_stops_before_the_first_lag_above_the_band() -> None:
    from porphyry_geomodel.domain.variography import stationary_window

    lags = np.arange(1.0, 7.0) * 20
    e = ExperimentalVariogram("x", lags, np.array([0.2, 0.6, 0.9, 1.3, 0.9, 1.5]), np.full(6, 99))
    use = stationary_window(e, upper=1.2, min_pairs=30)
    assert list(use) == [True, True, True, False, False, False]
    thin = ExperimentalVariogram("y", lags, np.array([0.2, 0.6, 0.9, 1.0, 0.9, 1.0]), np.full(6, 9))
    assert not stationary_window(thin, upper=1.2, min_pairs=30).any()


def test_unfolded_frame_flattens_a_sheet_against_its_base() -> None:
    from porphyry_geomodel.domain.variography import UnfoldedFrame

    base_xy = np.array([[0.0, 0.0], [100.0, 0.0], [0.0, 100.0], [100.0, 100.0]])
    base_z = np.array([50.0, 60.0, 70.0, 80.0])
    frame = UnfoldedFrame(base_xy, base_z)
    pts = np.array([[0.0, 0.0, 55.0], [100.0, 100.0, 85.0]])
    out = frame.unfold(pts)
    assert out[:, :2] == pytest.approx(pts[:, :2])
    assert out[:, 2] == pytest.approx([5.0, 5.0])  # 5 m above the base at both holes
    mid = frame.base_at(np.array([[50.0, 50.0]]))[0]
    assert 50.0 < mid < 80.0


def test_base_points_per_hole_are_the_lowest_composite_bottoms() -> None:
    from porphyry_geomodel.domain.variography import base_points

    xyz = np.array([[0.0, 0.0, 30.0], [0.0, 0.0, 26.0], [50.0, 0.0, 40.0]])
    hole = np.array([0, 0, 1])
    lengths = np.full(3, 4.0)
    xy, z = base_points(hole, xyz, lengths, np.array([0.0, 0.0, -1.0]))
    np.testing.assert_allclose(xy, [[0.0, 0.0], [50.0, 0.0]])
    assert z == pytest.approx([24.0, 38.0])


def test_a_zonal_structure_carries_a_finite_cap_and_is_not_tested_against_a_bound() -> None:
    cap = 10000.0
    zonal = Structure("spherical", 0.4, (cap, 80.0, 40.0), zonal=(True, False, False))
    m = VariogramModel(0.1, (Structure("spherical", 0.5, (60.0, 60.0, 30.0)), zonal), 0.0)
    along_major = model_gamma_along(m, direction_vector(0.0, 0.0), np.array([300.0]))[0]
    # within the 300 m search reach the capped part adds at most 4.5 % of its sill
    assert 0.6 < along_major <= 0.6 + 0.4 * 0.045 + 1e-12
    across = model_gamma_along(m, direction_vector(90.0, 0.0), np.array([500.0]))[0]
    assert across == pytest.approx(1.0)
    back = VariogramModel.from_dict(m.to_dict())
    assert back == m
    assert m.to_dict()["structures"][1]["ranges_m"][0] == cap  # JSON-safe and finite
    assert m.to_dict()["structures"][1]["zonal_axes"] == [True, False, False]
    lags = np.array([20.0, 40.0])
    dirs = [direction_vector(0.0, 0.0), direction_vector(90.0, 0.0), direction_vector(0.0, 90.0)]
    exps = tuple(
        ExperimentalVariogram(n, lags, model_gamma_along(m, d, lags), np.full(2, 50))
        for n, d in zip(("a", "b", "c"), dirs, strict=True)
    )
    # the cap lies beyond the 300 m bound, but it is declared, not fitted
    assert assess_fit(m, exps, dirs, (300.0, 300.0, 300.0), FitCriteria()).ranges_inside
