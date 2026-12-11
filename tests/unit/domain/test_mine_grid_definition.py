"""Machine-readable mine grid: the definition built from the fit (spec 005 B, AC90)."""

import json
import math
import re

import numpy as np
import pytest

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.helmert import ControlPoint, fit_helmert_2d
from porphyry_geomodel.domain.mine_grid_definition import MineGridDefinition

TRUE = MineGridTransform(10000.0, 20000.0, 270000.0, 9780000.0, 27.0, scale=1.00018)
REFERENCE = (10000.0, 20000.0)


def _definition(noise_sd: float = 0.01) -> MineGridDefinition:
    rng = np.random.default_rng(3)
    points = []
    for i, (x, y) in enumerate(
        [(9200, 19300), (10800, 19250), (10900, 20800), (9150, 20850), (10000, 20000)]
    ):
        e, n = TRUE.to_utm(float(x), float(y))
        points.append(
            ControlPoint(
                f"CP{i + 1}",
                float(x),
                float(y),
                float(e + rng.normal(0, noise_sd)),
                float(n + rng.normal(0, noise_sd)),
            )
        )
    fit = fit_helmert_2d(points)
    return MineGridDefinition(
        name="Test mine grid (synthetic)",
        fit=fit,
        control_points=tuple(points),
        transform=fit.to_transform(*REFERENCE, rl_offset=1000.0),
        utm_epsg=9490,
        utm_name="SRGI2013 / UTM zone 50S",
    )


def _apply_pipeline(pipeline: str, e: float, n: float, h: float) -> tuple[float, float, float]:
    """Apply the affine steps of the pipeline string with plain arithmetic (no PROJ)."""
    x, y, z = e, n, h
    for step in pipeline.split("+step")[1:]:
        assert "+proj=affine" in step
        p = {k: float(v) for k, v in re.findall(r"\+(\w+)=(-?[0-9.eE+-]+)", step) if k != "proj"}
        x, y, z = (
            p.get("xoff", 0.0) + p.get("s11", 1.0) * x + p.get("s12", 0.0) * y,
            p.get("yoff", 0.0) + p.get("s21", 0.0) * x + p.get("s22", 1.0) * y,
            p.get("zoff", 0.0) + z,
        )
    return x, y, z


def test_pipeline_reproduces_the_transform_without_proj() -> None:
    d = _definition()
    pipeline = d.proj_pipeline()
    assert pipeline.startswith("+proj=pipeline")
    for p in d.control_points:
        e, n = d.transform.to_utm(p.mine_x, p.mine_y)
        x, y, z = _apply_pipeline(pipeline, float(e), float(n), 25.0)
        assert x == pytest.approx(p.mine_x, abs=1e-9)
        assert y == pytest.approx(p.mine_y, abs=1e-9)
        assert z == pytest.approx(1025.0, abs=1e-12)  # RL = elevation + 1000


def test_wkt2_is_a_three_axis_engineering_crs() -> None:
    wkt = _definition().wkt2()
    assert wkt.startswith('ENGCRS["Test mine grid (synthetic)"')
    assert wkt.count("AXIS[") == 3
    assert "reduced level" in wkt
    assert "LENGTHUNIT" in wkt


def test_dict_holds_parameters_errors_control_points_and_residuals() -> None:
    d = _definition()
    data = json.loads(json.dumps(d.to_dict()))  # JSON-serialisable
    h = data["helmert"]
    assert h["scale"] == d.fit.scale
    assert h["rotation_deg"] == d.fit.rotation_deg
    assert h["a"] == pytest.approx(d.fit.scale * math.cos(math.radians(d.fit.rotation_deg)))
    assert h["b"] == pytest.approx(d.fit.scale * math.sin(math.radians(d.fit.rotation_deg)))
    assert (h["tx_m"], h["ty_m"]) == (d.fit.tx, d.fit.ty)
    se = data["standard_errors"]
    assert se["scale"] == d.fit.scale_sd
    assert se["rotation_deg"] == d.fit.rotation_sd_deg
    assert se["degrees_of_freedom"] == 2 * 5 - 4
    assert se["sigma0_m"] == d.fit.sigma0_m
    assert len(data["control_points"]) == 5
    first = data["control_points"][0]
    assert {
        "point_id",
        "mine_x",
        "mine_y",
        "utm_e",
        "utm_n",
        "residual_e_m",
        "residual_n_m",
    } <= set(first)
    assert data["proj_pipeline_utm_to_mine"] == d.proj_pipeline()
    assert data["wkt2"] == d.wkt2()
    assert data["rl_offset_m"] == 1000.0


def test_translation_standard_error_follows_the_normal_equations() -> None:
    """Direct check of sd(tx) = sigma0 sqrt(1/k + (xm^2 + ym^2)/S) by propagating the covariance."""
    d = _definition()
    pts = d.control_points
    x = np.array([p.mine_x for p in pts])
    y = np.array([p.mine_y for p in pts])
    k = len(pts)
    # unknowns (a, b, tx, ty): E = tx + a x + b y and N = ty + a y - b x
    design = np.vstack(
        [
            np.column_stack([x, y, np.ones(k), np.zeros(k)]),
            np.column_stack([y, -x, np.zeros(k), np.ones(k)]),
        ]
    )
    cov = (d.fit.sigma0_m or 0.0) ** 2 * np.linalg.inv(design.T @ design)
    assert d.translation_sd_m == pytest.approx(math.sqrt(cov[2, 2]), rel=1e-9)
    assert d.translation_sd_m == pytest.approx(math.sqrt(cov[3, 3]), rel=1e-9)
