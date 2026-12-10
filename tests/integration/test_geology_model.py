"""The synthetic geometry honours the geological requirements of spec 001 §5."""

import numpy as np
import pytest

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.drilling import plan_holes
from porphyry_geomodel.infrastructure.synthetic.geology import (
    AND,
    BRX,
    DYK,
    HYP,
    LCH,
    OXD,
    PO2,
    POR,
    SUP,
    VCL,
    GeologyModel,
)
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField


@pytest.fixture(scope="module")
def geo() -> GeologyModel:
    return GeologyModel(SyntheticConfig())


def test_stock_is_blind_elongated_northwest_and_narrows_upward(geo: GeologyModel) -> None:
    cfg = geo.cfg
    cx, cy = cfg.mine_grid.centre_e, cfg.mine_grid.centre_n
    # Blind: nothing of the stock at or above the topography.
    xs = cx + np.linspace(-400, 400, 81)
    gx, gy = np.meshgrid(xs, cy + np.linspace(-400, 400, 81))
    top = geo.topography(gx, gy)
    assert not geo.in_stock(gx, gy, top).any()

    def footprint(z: float) -> tuple[float, float]:
        mask = geo.in_stock(gx, gy, np.full_like(gx, z)) & ~geo.in_dyke(gx, gy, np.full_like(gx, z))
        u = (gx - cx)[mask]
        v = (gy - cy)[mask]
        pts = np.column_stack([u, v])
        cov = np.cov(pts.T)
        _w, vec = np.linalg.eigh(cov)
        major = vec[:, 1]
        azimuth = (np.degrees(np.arctan2(major[0], major[1])) + 360) % 180
        return float(mask.sum()), float(azimuth)

    deep_area, deep_az = footprint(1000.0)
    shallow_area, _ = footprint(1330.0)
    assert deep_area > 2.0 * shallow_area > 0
    assert abs(deep_az - 135.0) < 12.0  # N315 == N135 for an axis


def test_unit_stack_dyke_cuts_everything_and_host_is_two_units(geo: GeologyModel) -> None:
    cx, cy = geo.cx, geo.cy
    x = cx + np.random.default_rng(0).uniform(-500, 500, 4000)
    y = cy + np.random.default_rng(1).uniform(-500, 500, 4000)
    z = np.random.default_rng(2).uniform(900, 1400, 4000)
    unit = geo.unit(x, y, z)
    # spec 003 AC46: two intrusive phases and a breccia join the host, the stock and the dyke
    assert {AND, VCL, POR, DYK, PO2, BRX} == set(np.unique(unit))
    assert (unit[geo.in_dyke(x, y, z)] == DYK).all()  # the dyke wins over the stock
    # Dyke: planar, NE-striking; thickness within 10-20 m.
    line = np.linspace(-500, 500, 1001)
    across = np.array(
        [
            geo.in_dyke(np.array([cx - 40 + 0.0 + t]), np.array([cy + 60.0]), np.array([1250.0]))[0]
            for t in line
        ]
    )
    width_e = across.sum()  # metres of E-W traverse inside the dyke
    thickness = width_e * np.sin(np.radians(80)) * np.sin(np.radians(45))  # normal distance
    assert 8.0 < thickness < 22.0


def test_weathering_is_parallel_to_topography_and_ordered(geo: GeologyModel) -> None:
    cx, cy = geo.cx, geo.cy
    rng = np.random.default_rng(3)
    x, y = cx + rng.uniform(-300, 300, 500), cy + rng.uniform(-300, 300, 500)
    top = geo.topography(x, y)
    depths = np.linspace(0, 200, 201)
    for xi, yi, ti in zip(x[:50], y[:50], top[:50], strict=True):
        w = geo.weathering(np.full_like(depths, xi), np.full_like(depths, yi), ti - depths)
        assert (np.diff(w.astype(int)) >= 0).all()  # LCH, OXD, SUP, HYP with depth
        assert w[-1] == HYP
        # the profile follows the (flatter) paleo-water-table: in a valley below it the rock is
        # fresh from the ground down, so the surface zone is not always the leached cap (AC48)
        assert w[0] in (LCH, OXD, HYP)
    # Over the core the profile stays inside the configured thicknesses (AC48: thinner profile).
    wcfg = geo.cfg.weathering
    d = np.linspace(0, 150, 1501)
    wc = geo.weathering(
        np.full_like(d, cx),
        np.full_like(d, cy),
        geo.topography(np.array([cx]), np.array([cy]))[0] - d,
    )
    base = {k: d[wc == k].max() if (wc == k).any() else 0.0 for k in (LCH, OXD, SUP)}
    assert base[LCH] <= wcfg.leach_max_m + 0.2
    assert base[OXD] <= wcfg.profile_max_m + 0.2
    assert base[SUP] <= wcfg.profile_max_m + wcfg.supergene_max_m + 0.2
    # ... and a ridge (the highest ground of the area) does carry a leached cap
    gx, gy = np.meshgrid(np.linspace(cx - 500, cx + 500, 41), np.linspace(cy - 500, cy + 500, 41))
    height = geo.topography(gx.ravel(), gy.ravel())
    ridge = int(np.argmax(height))
    depth_ridge = np.linspace(0, 150, 1501)
    w_ridge = geo.weathering(
        np.full_like(depth_ridge, gx.ravel()[ridge]),
        np.full_like(depth_ridge, gy.ravel()[ridge]),
        height[ridge] - depth_ridge,
    )
    assert (w_ridge == LCH).any()


def test_grade_trend_decays_from_the_core_and_zones_scale_copper() -> None:
    cfg = SyntheticConfig()
    geo = GeologyModel(cfg)
    field = GradeField(cfg, geo)
    cx, cy = cfg.mine_grid.centre_e, cfg.mine_grid.centre_n
    zero = np.zeros(1)
    # Same depth below surface, increasing distance along the minor axis: trend only (no residual).
    z = cfg.stock.apex_rl - 150.0
    distances = np.array([0.0, 80.0, 160.0, 320.0])
    x = cx + distances * np.sin(np.radians(45.0))
    y = cy + distances * np.cos(np.radians(45.0))
    cu, au = field._grades(x, y, np.full_like(x, z), np.zeros_like(x), np.zeros_like(x))
    # The core at this depth is the late low-grade phase (PO2), which dilutes the trend (AC46);
    # outside it the trend decays with distance from the core.
    assert geo.unit(x[:1], y[:1], np.full(1, z))[0] == PO2
    assert cu[0] < cu[1]
    assert au[0] < au[1]
    assert (np.diff(cu[1:]) < 0).all()
    assert (np.diff(au[1:]) < 0).all()
    top = float(geo.topography(zero + cx, zero + cy)[0])

    # Supergene is richer than the hypogene trend below it, leached cap is depleted.
    def cu_at(depth: float) -> float:
        zz = np.array([top - depth])
        return float(field._grades(zero + cx, zero + cy, zz, zero, zero)[0][0])

    assert cu_at(5.0) < 0.2 * cu_at(120.0)
    assert cu_at(70.0) > 1.2 * cu_at(120.0)


def test_drilling_programme_follows_the_specification() -> None:
    cfg = SyntheticConfig()
    geo = GeologyModel(cfg)
    holes = plan_holes(cfg, geo)
    assert len(holes) == 120
    collars = np.array([[h.x, h.y] for h in holes])
    assert (np.array([h.max_depth for h in holes]) >= 250).all()
    assert (np.array([h.max_depth for h in holes]) <= 600).all()
    dips = np.array([h.survey_dips[0] for h in holes])
    assert (dips <= -55 + 1e-9).all()
    assert (dips >= -70 - 1e-9).all()
    az = np.array([h.survey_azimuths[0] for h in holes])
    assert np.ptp(az) > 180  # varied azimuths
    assert all(np.all(np.diff(h.survey_depths) == 30.0) for h in holes)
    # Realistic small deviation: less than 15 degrees of total orientation change.
    assert all(abs(h.survey_dips[-1] - h.survey_dips[0]) < 15 for h in holes)
    # Collars sit on the topography, within the scatter of a DGPS elevation (AC50 checks it
    # against the DTM, so the generator must not place collars exactly on the surface).
    topo = geo.topography(collars[:, 0], collars[:, 1])
    offset = np.array([h.z for h in holes]) - topo
    assert np.abs(offset).max() < 5.0 * cfg.drilling.collar_gps_sd
    assert offset.std() > 0.3 * cfg.drilling.collar_gps_sd


def test_pad_layout_fails_loudly_when_it_cannot_place_the_holes() -> None:
    cfg = SyntheticConfig(drilling={"n_holes": 400})
    with pytest.raises(ValueError, match="pad layout"):
        plan_holes(cfg, GeologyModel(cfg))
