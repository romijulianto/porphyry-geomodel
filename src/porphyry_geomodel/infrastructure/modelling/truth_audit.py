"""Accuracy of the model against the generator's true geometry (synthetic data only).

This is the one place where the model meets the truth, and it only *measures*: the model is
built from drillhole logs alone. Points are sampled below topography within a distance of the
drilling, where the model is supposed to be informed.
"""

import numpy as np

from porphyry_geomodel.domain.structural import (
    LITHOLOGY_CODES,
    StructuralInputs,
    modelled_lithology,
)
from porphyry_geomodel.infrastructure.modelling.gempy_modeller import GempyGeologicalModel
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.geology import UNIT_CODES, GeologyModel


class SyntheticTruthAuditor:
    """``ModelAuditor`` comparing against ``GeologyModel`` on random points near the holes."""

    def __init__(self, config: SyntheticConfig, n_points: int = 6000, radius_m: float = 100.0):
        """Sample ``n_points`` candidate points; keep those within ``radius_m`` of the holes."""
        self._geo = GeologyModel(config)
        self._n = n_points
        self._radius = radius_m

    def audit(self, model: object, inputs: StructuralInputs) -> dict[str, float]:  # type: ignore[override]
        """Accuracy figures (fractions in 0..1, topography error in metres)."""
        from scipy.spatial import cKDTree

        assert isinstance(model, GempyGeologicalModel)
        rng = np.random.default_rng(7)
        lo, hi = np.array(inputs.extent[0::2]), np.array(inputs.extent[1::2])
        pts = rng.uniform(lo, hi, (self._n * 4, 3))
        dist, _ = cKDTree(inputs.support_points).query(pts)
        pts = pts[dist <= self._radius]
        pts = pts[pts[:, 2] < self._geo.topography(pts[:, 0], pts[:, 1])][: self._n]
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        # the model keeps one stock: the late phase and the breccia count as the stock
        to_model = np.array(
            [LITHOLOGY_CODES.index(modelled_lithology(c)) for c in UNIT_CODES], dtype=np.int8
        )
        true_lith = to_model[self._geo.unit(x, y, z)]
        pred_lith = model.lithology_at(pts)
        true_w = self._geo.weathering(x, y, z)
        pred_w = model.weathering_at(pts)
        out = {
            "n_points": float(len(pts)),
            "lithology_accuracy": float((pred_lith == true_lith).mean()),
            "weathering_accuracy": float((pred_w == true_w).mean()),
        }
        for k, code in enumerate(LITHOLOGY_CODES):
            t, p = true_lith == k, pred_lith == k
            out[f"{code}_recall"] = float(p[t].mean()) if t.any() else float("nan")
            out[f"{code}_precision"] = float(t[p].mean()) if p.any() else float("nan")
        gx, gy = np.meshgrid(
            np.linspace(inputs.extent[0] + 150, inputs.extent[1] - 150, 40),
            np.linspace(inputs.extent[2] + 150, inputs.extent[3] - 150, 40),
        )
        near = cKDTree(inputs.support_points[:, :2]).query(
            np.column_stack([gx.ravel(), gy.ravel()])
        )[0]
        err = model.topography_at(np.column_stack([gx.ravel(), gy.ravel()])) - self._geo.topography(
            gx.ravel(), gy.ravel()
        )
        out["topography_rmse_m"] = float(np.sqrt(np.mean(err[near <= 100.0] ** 2)))
        return out
