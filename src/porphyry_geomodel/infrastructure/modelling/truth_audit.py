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


def _scores(true_k: np.ndarray, pred_k: np.ndarray) -> dict[str, float]:
    """Precision, recall, F1 and IoU of one unit (``nan`` where undefined)."""
    tp = float((true_k & pred_k).sum())
    fp = float((~true_k & pred_k).sum())
    fn = float((true_k & ~pred_k).sum())
    nan = float("nan")
    precision = tp / (tp + fp) if tp + fp else nan
    recall = tp / (tp + fn) if tp + fn else nan
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else nan
    iou = tp / (tp + fp + fn) if tp + fp + fn else nan
    return {"precision": precision, "recall": recall, "f1": f1, "iou": iou}


class SyntheticTruthAuditor:
    """``ModelAuditor`` comparing against ``GeologyModel`` on random points near the holes."""

    def __init__(
        self,
        config: SyntheticConfig,
        n_points: int = 6000,
        radius_m: float = 100.0,
        fault_band_m: float = 50.0,
    ):
        """Sample ``n_points`` candidate points; keep those within ``radius_m`` of the holes.

        A second sample is drawn within ``fault_band_m`` of the true fault plane, so the volume the
        fault interpretation affects is scored on its own (spec 004 AC73).
        """
        self._geo = GeologyModel(config)
        self._fault_enabled = config.fault.enabled
        self._throw = config.fault.throw_m
        self._n = n_points
        self._radius = radius_m
        self._band = fault_band_m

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
        stock = _scores(
            true_lith == LITHOLOGY_CODES.index("POR"), pred_lith == LITHOLOGY_CODES.index("POR")
        )
        out["POR_f1"], out["POR_iou"] = stock["f1"], stock["iou"]
        out.update(self._near_fault(model, inputs, to_model))
        out.update(self._fault_error(inputs))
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

    def _near_fault(
        self, model: GempyGeologicalModel, inputs: StructuralInputs, to_model: np.ndarray
    ) -> dict[str, float]:
        """Lithology accuracy and host-unit F1 within ``fault_band_m`` of the true fault plane."""
        from scipy.spatial import cKDTree

        if not self._fault_enabled:
            return {}
        rng = np.random.default_rng(11)
        lo, hi = np.array(inputs.extent[0::2]), np.array(inputs.extent[1::2])
        pts = rng.uniform(lo, hi, (self._n * 40, 3))
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        pts = pts[np.abs(self._geo.fault_distance(x, y, z)) <= self._band]
        dist, _ = cKDTree(inputs.support_points).query(pts)
        pts = pts[dist <= self._radius]
        pts = pts[pts[:, 2] < self._geo.topography(pts[:, 0], pts[:, 1])][: self._n]
        if not len(pts):
            return {"n_points_near_fault": 0.0}
        true_lith = to_model[self._geo.unit(pts[:, 0], pts[:, 1], pts[:, 2])]
        pred = model.lithology_at(pts)
        vcl = LITHOLOGY_CODES.index("VCL")
        return {
            "n_points_near_fault": float(len(pts)),
            "lithology_accuracy_near_fault": float((pred == true_lith).mean()),
            "VCL_f1_near_fault": _scores(true_lith == vcl, pred == vcl)["f1"],
        }

    def _fault_error(self, inputs: StructuralInputs) -> dict[str, float]:
        """How far the model's fault is from the true one: angle, offset and throw error."""
        f = inputs.fault
        if f is None or not self._fault_enabled:
            return {}
        true_n = np.array(self._geo._fault_normal)
        angle = float(np.degrees(np.arccos(np.clip(abs(true_n @ np.array(f.normal)), -1.0, 1.0))))
        offset = float(self._geo.fault_distance(*np.array(f.point, dtype=float)))
        return {
            "fault_angle_error_deg": angle,
            "fault_offset_m": offset,
            "fault_throw_error_m": float(f.throw_m - self._throw),
        }
