"""Variogram axes (spec 005 AC94): ordered principal form, finite zonal cap, export conventions."""

import numpy as np
import pytest

from porphyry_geomodel.domain.variogram_axes import (
    datamine_zxy_angles,
    frame_angles,
    line_direction,
    plane_orientation,
    principal_structures,
    shared_frame,
)
from porphyry_geomodel.domain.variography import (
    Structure,
    VariogramModel,
    direction_vector,
    rotation_axes,
    zonal_departure,
)

CAP = 10000.0
#: The stock Cu model of the phase-3 default run in its fitting frame (geological prior N315,
#: flat): its longest ranges sit on the third axis, which the old table called "minor".
STOCK = VariogramModel(
    0.207,
    (
        Structure("spherical", 0.64, (67.0, 25.0, 84.0)),
        Structure("spherical", 0.21, (103.0, CAP, 412.0), zonal=(False, True, False)),
    ),
    315.0,
)


def _same_line(a: np.ndarray, b: np.ndarray) -> bool:
    return bool(abs(abs(float(np.dot(a, b))) - 1.0) < 1e-9)


def test_a_range_must_be_finite_and_a_zonal_axis_carries_a_declared_cap() -> None:
    with pytest.raises(ValueError, match="finite"):
        Structure("spherical", 1.0, (float("inf"), 10.0, 10.0))
    s = Structure("spherical", 1.0, (CAP, 10.0, 10.0), zonal=(True, False, False))
    assert s.zonal == (True, False, False)
    back = VariogramModel.from_dict(VariogramModel(0.1, (s,), 0.0).to_dict())
    assert back.structures[0].zonal == (True, False, False)


def test_the_zonal_cap_departs_from_a_zonal_structure_by_a_stated_fraction() -> None:
    # a spherical structure of range 10 km keeps 95.5 % of its covariance at the 300 m search
    # reach: the capped model reproduces the zonal one within 4.5 % of that structure's sill
    assert zonal_departure("spherical", CAP, 300.0) == pytest.approx(0.045, abs=1e-4)
    assert zonal_departure("spherical", CAP, 0.0) == 0.0
    assert zonal_departure("exponential", CAP, 300.0) == pytest.approx(1 - np.exp(-0.09))


def test_principal_form_orders_each_structure_and_names_the_direction_of_each_axis() -> None:
    first, second = principal_structures(STOCK)
    assert first.ranges == (84.0, 67.0, 25.0)
    assert line_direction(first.axes[0])[1] == pytest.approx(90.0)  # major axis vertical
    assert line_direction(first.axes[1]) == pytest.approx((315.0, 0.0))
    assert _same_line(first.axes[2], direction_vector(45.0, 0.0))
    assert first.zonal == (False, False, False)
    assert second.ranges == (CAP, 412.0, 103.0)
    assert second.zonal == (True, False, False)  # the cap is the longest range and says so
    assert _same_line(second.axes[0], direction_vector(45.0, 0.0))
    assert line_direction(second.axes[1])[1] == pytest.approx(90.0)
    assert line_direction(second.axes[2]) == pytest.approx((315.0, 0.0))


def test_principal_angles_rebuild_the_ordered_axes_and_the_same_covariance() -> None:
    rng = np.random.default_rng(5)
    d = rng.normal(0.0, 120.0, (400, 3))
    for model in (STOCK, _random_model(rng), _random_model(rng)):
        total = np.zeros(len(d))
        for p in principal_structures(model):
            axes = rotation_axes(p.azimuth_deg, p.plunge_deg, p.rotation_deg)
            for k in range(3):
                assert _same_line(axes[k], p.axes[k])
            one = VariogramModel(
                0.0, (Structure(p.kind, p.sill, p.ranges),), p.azimuth_deg,
                plunge_deg=p.plunge_deg, rotation_deg=p.rotation_deg,
            )  # fmt: skip
            total = total + one.structural_covariance(d)
        np.testing.assert_allclose(total, model.structural_covariance(d), atol=1e-12)


def test_every_principal_structure_is_ordered_and_finite() -> None:
    rng = np.random.default_rng(11)
    for _ in range(200):
        for p in principal_structures(_random_model(rng)):
            assert all(np.isfinite(p.ranges))
            assert p.ranges[0] >= p.ranges[1] >= p.ranges[2] > 0
            assert all(line_direction(v)[1] >= 0.0 for v in p.axes)  # lines point down
            np.testing.assert_allclose(p.axes @ p.axes.T, np.eye(3), atol=1e-12)


def test_shared_frame_orders_the_axes_by_the_dominant_structure() -> None:
    frame = shared_frame(STOCK)
    assert frame.dominant == 0  # the larger sill
    assert frame.ranges[0] == (84.0, 67.0, 25.0)
    assert frame.ranges[1] == (412.0, 103.0, CAP)  # the same three lines for every structure
    assert frame.zonal[1] == (False, False, True)
    assert line_direction(frame.axes[0])[1] == pytest.approx(90.0)
    d = np.random.default_rng(2).normal(0.0, 100.0, (300, 3))
    az, pl, rot = frame_angles(frame.axes[0], frame.axes[1])
    rebuilt = VariogramModel(
        STOCK.nugget,
        tuple(
            Structure(s.kind, s.sill, r, zonal=z)
            for s, r, z in zip(STOCK.structures, frame.ranges, frame.zonal, strict=True)
        ),
        az, plunge_deg=pl, rotation_deg=rot,
    )  # fmt: skip
    np.testing.assert_allclose(rebuilt.covariance(d), STOCK.covariance(d), atol=1e-12)


def _datamine_frame(a: float, b: float, c: float) -> np.ndarray:
    """Axes after the documented rotations: Z, then the new X, then the new Y (VAXIS 3, 1, 2).

    Each angle turns the current axes clockwise when viewed along the positive rotation axis
    towards the origin (Datamine Studio RM help, "Search Volumes"), i.e. by ``-angle`` under
    the right-hand rule. Written independently of the code under test (Rodrigues' formula).
    """
    axes = np.eye(3)  # rows X, Y, Z: east, north, up
    for k, angle in ((2, a), (0, b), (1, c)):
        u = axes[k]
        phi = -np.radians(angle)
        ux = np.array([[0.0, -u[2], u[1]], [u[2], 0.0, -u[0]], [-u[1], u[0], 0.0]])
        r = np.cos(phi) * np.eye(3) + np.sin(phi) * ux + (1 - np.cos(phi)) * np.outer(u, u)
        axes = axes @ r.T
    return axes


def test_datamine_angles_turn_x_y_z_onto_the_semi_major_major_and_minor_axes() -> None:
    # the documented example: azimuth 20 about Z, then a dip of 40 about the new X
    y = _datamine_frame(20.0, 40.0, 0.0)[1]
    assert line_direction(y) == pytest.approx((20.0, 40.0))
    rng = np.random.default_rng(7)
    for model in (STOCK, *(_random_model(rng) for _ in range(50))):
        frame = shared_frame(model)
        a, b, c = datamine_zxy_angles(frame.axes[1], frame.axes[0])
        got = _datamine_frame(a, b, c)
        assert _same_line(got[0], frame.axes[1])  # X: semi-major, ST n PAR1
        assert _same_line(got[1], frame.axes[0])  # Y: major, ST n PAR2
        assert _same_line(got[2], frame.axes[2])  # Z: minor, ST n PAR3
        assert 0.0 <= b <= 90.0


def test_plane_of_the_major_and_semi_major_axes_with_the_pitch_of_the_major() -> None:
    first = principal_structures(STOCK)[0]
    dip, dip_azimuth, pitch = plane_orientation(*first.axes)
    assert dip == pytest.approx(90.0)
    assert dip_azimuth % 180.0 == pytest.approx(45.0)  # the plane strikes N315
    assert pitch == pytest.approx(90.0)  # major axis straight down the plane
    flat = rotation_axes(30.0, 20.0, 0.0)  # major plunging 20 towards N030, semi horizontal
    dip, dip_azimuth, pitch = plane_orientation(*flat)
    assert dip == pytest.approx(20.0)
    assert dip_azimuth == pytest.approx(30.0)
    assert pitch == pytest.approx(90.0)


def _random_model(rng: np.random.Generator) -> VariogramModel:
    structures = []
    for _ in range(int(rng.integers(1, 3))):
        zonal = tuple(bool(v) for v in rng.random(3) < 0.2)
        ranges = tuple(CAP if z else float(rng.uniform(5.0, 600.0)) for z in zonal)
        structures.append(Structure("spherical", float(rng.uniform(0.1, 1.0)), ranges, zonal))  # type: ignore[arg-type]
    return VariogramModel(
        float(rng.uniform(0.0, 0.5)), tuple(structures), float(rng.uniform(0.0, 360.0)),
        plunge_deg=float(rng.uniform(0.0, 90.0)), rotation_deg=float(rng.uniform(0.0, 180.0)),
    )  # fmt: skip
