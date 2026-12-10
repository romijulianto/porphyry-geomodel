"""Orchestrates the synthetic Bukit Hijau drillhole database (``SyntheticPorphyryGenerator``)."""

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.domain.validation import DefectType
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.defects import inject_defects
from porphyry_geomodel.infrastructure.synthetic.drilling import plan_holes
from porphyry_geomodel.infrastructure.synthetic.geology import (
    UNIT_CODES,
    WEATHERING_CODES,
    GeologyModel,
)
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField
from porphyry_geomodel.infrastructure.synthetic.qaqc_inserts import (
    assign_batches,
    build_qc,
    crm_table,
)
from porphyry_geomodel.infrastructure.synthetic.sampling import sample_holes

Array = NDArray[np.float64]
TABLE_NAMES = ("collar", "survey", "assay", "lithology", "qc", "crm")


@dataclass
class SyntheticDataset:
    """All generated tables (string-formatted exactly as written), the manifest and the truth."""

    tables: dict[str, pd.DataFrame]
    manifest: dict[str, Any]
    truth: dict[str, Array] = field(default_factory=dict)


def _fmt(values: pd.Series, decimals: int) -> pd.Series:
    return values.map(lambda v: f"{v:.{decimals}f}")


class SyntheticPorphyryGenerator:
    """Seeded, config-driven generator. The same config always yields the same dataset."""

    def __init__(self, config: SyntheticConfig) -> None:
        self.config = config
        self.geology = GeologyModel(config)
        self.field = GradeField(config, self.geology)

    def generate(self, *, defects: bool = True, truth: bool = True) -> SyntheticDataset:
        """Build the dataset. ``defects=False`` gives the defect-free variant (AC3)."""
        cfg = self.config
        rng = np.random.default_rng(cfg.seed + 2)
        holes = plan_holes(cfg, self.geology)
        sampled = sample_holes(cfg, holes, self.geology, self.field, rng)
        samples = sampled.samples
        samples["batch_id"] = assign_batches(len(samples), cfg.qaqc.batch_size)

        biased: str | None = None
        batches = sorted(samples["batch_id"].unique())
        if defects and cfg.defects.biased_crm_batch > 0:
            biased = str(np.random.default_rng(cfg.seed + 4).choice(batches[3:-3]))
        qc = build_qc(cfg, samples, np.random.default_rng(cfg.seed + 3), biased_batch=biased)
        contaminated: list[str] = []
        if defects:
            contaminated = self._contaminate_blanks(qc, samples, biased)

        tables = {
            "collar": pd.DataFrame(
                {
                    "hole_id": [h.hole_id for h in holes],
                    "x_mine": [h.x for h in holes],
                    "y_mine": [h.y for h in holes],
                    "z_rl": [h.z for h in holes],
                    "max_depth": [h.max_depth for h in holes],
                    "hole_type": "DD",
                    "drilled_on": [h.drilled_on.isoformat() for h in holes],
                }
            ),
            "survey": pd.DataFrame(
                [
                    (h.hole_id, d, a, p)
                    for h in holes
                    for d, a, p in zip(
                        h.survey_depths, h.survey_azimuths, h.survey_dips, strict=True
                    )
                ],
                columns=["hole_id", "depth", "azimuth", "dip"],
            ),
            "assay": samples.assign(
                cu_pct=_fmt(samples["cu_pct"], 4), au_ppm=_fmt(samples["au_ppm"], 3)
            )[["sample_id", "hole_id", "from_m", "to_m", "cu_pct", "au_ppm", "batch_id"]],
            "lithology": sampled.lithology,
            "qc": qc.assign(cu_pct=_fmt(qc["cu_pct"], 4), au_ppm=_fmt(qc["au_ppm"], 3)),
            "crm": crm_table(cfg),
        }
        details: dict[str, list[dict[str, Any]]] = {}
        if defects:
            details = inject_defects(tables, cfg.defects, np.random.default_rng(cfg.seed + 5))
            if biased:
                details[DefectType.BIASED_CRM_BATCH] = [{"batch_id": biased}]
            details[DefectType.BLANK_CONTAMINATION] = [{"sample_id": s} for s in contaminated]
        manifest = {
            "seed": cfg.seed,
            "defect_free": not defects,
            "n_holes": len(holes),
            "n_samples": len(samples),
            "n_qc_samples": len(qc),
            "n_batches": len(batches),
            "counts": {k: len(v) for k, v in sorted(details.items())},
            "details": dict(sorted(details.items())),
        }
        dataset = SyntheticDataset(tables=tables, manifest=manifest)
        if truth:
            dataset.truth = self._truth_grid()
        return dataset

    def _contaminate_blanks(
        self, qc: pd.DataFrame, samples: pd.DataFrame, biased: str | None
    ) -> list[str]:
        """Carry-over: blanks that follow the highest-grade samples read high."""
        n = self.config.defects.blank_contamination
        cu_by_id = samples.set_index("sample_id")["cu_pct"]
        blanks = qc[(qc["qc_type"] == "blank") & (qc["batch_id"] != biased)].copy()
        blanks["prev_cu"] = blanks["preceding_sample_id"].map(cu_by_id)
        chosen = blanks.sort_values(["prev_cu", "sample_id"], ascending=[False, True]).head(n)
        rng = np.random.default_rng(self.config.seed + 6)
        q = self.config.qaqc
        for idx in chosen.index:
            qc.loc[idx, "cu_pct"] = q.contamination_cu * rng.uniform(0.6, 1.4)
            qc.loc[idx, "au_ppm"] = q.contamination_au * rng.uniform(0.6, 1.4)
        return [str(s) for s in qc.loc[chosen.index, "sample_id"]]

    def _truth_grid(self) -> dict[str, Array]:
        t, grid = self.config.truth, self.config.mine_grid
        s = t.spacing
        xs = grid.centre_e + np.arange(-t.half_width + s / 2, t.half_width, s)
        ys = grid.centre_n + np.arange(-t.half_width + s / 2, t.half_width, s)
        zs = t.rl_min + s / 2 + np.arange(0, int((t.rl_max - t.rl_min) / s)) * s
        cu, au = self.field.on_grid(xs, ys, zs)
        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        air = gz > self.geology.topography(gx, gy)
        unit = self.geology.unit(gx, gy, gz)
        weath = self.geology.weathering(gx, gy, gz)
        cu = np.where(air, np.nan, cu).astype(np.float32)
        au = np.where(air, np.nan, au).astype(np.float32)
        return {
            "x": xs,
            "y": ys,
            "z": zs,
            "cu_pct": cu,
            "au_ppm": au,
            "unit": np.where(air, -1, unit).astype(np.int8),
            "weathering": np.where(air, -1, weath).astype(np.int8),
        }


__all__ = [
    "TABLE_NAMES",
    "UNIT_CODES",
    "WEATHERING_CODES",
    "SyntheticDataset",
    "SyntheticPorphyryGenerator",
]
