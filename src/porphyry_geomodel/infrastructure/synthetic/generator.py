"""Orchestrates the synthetic Bukit Hijau drillhole database (``SyntheticPorphyryGenerator``)."""

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.domain.validation import DefectType
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.defects import inject_defects
from porphyry_geomodel.infrastructure.synthetic.delivery import (
    DeliveryFrame,
    deliver_collars,
    deliver_surveys,
)
from porphyry_geomodel.infrastructure.synthetic.drilling import plan_holes
from porphyry_geomodel.infrastructure.synthetic.geology import (
    OXD,
    SUP,
    UNIT_CODES,
    WEATHERING_CODES,
    GeologyModel,
)
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField
from porphyry_geomodel.infrastructure.synthetic.logging_sim import log_holes
from porphyry_geomodel.infrastructure.synthetic.qaqc_inserts import (
    assign_batches,
    batch_dates,
    build_qc,
    crm_table,
)
from porphyry_geomodel.infrastructure.synthetic.sampling import (
    ASSAYED,
    NOT_SAMPLED,
    sample_holes,
)

Array = NDArray[np.float64]
TABLE_NAMES = (
    "collar",
    "survey",
    "assay",
    "lithology",
    "alteration",
    "recovery",
    "density",
    "seqcu",
    "multielement",
    "qc",
    "crm",
)
TRUTH_TABLE_NAMES = ("true_log",)


@dataclass
class SyntheticDataset:
    """All generated tables (string-formatted exactly as written), the manifest and the truth."""

    tables: dict[str, pd.DataFrame]
    manifest: dict[str, Any]
    truth: dict[str, Array] = field(default_factory=dict)
    truth_tables: dict[str, pd.DataFrame] = field(default_factory=dict)


def _fmt(values: pd.Series, decimals: int) -> pd.Series:
    return values.map(lambda v: f"{v:.{decimals}f}")


class SyntheticPorphyryGenerator:
    """Seeded, config-driven generator. The same config always yields the same dataset.

    With a ``frame`` (site georeference and geomagnetic reference) the collar and survey tables are
    written as the surveyors deliver them: SRGI2013 / UTM 50S fixes with ellipsoidal heights, and
    readings in each instrument's own north reference (``delivery``). Without it they are written
    straight in the mine grid (``north_ref = MINE``), as an already reduced export.
    """

    def __init__(self, config: SyntheticConfig, frame: DeliveryFrame | None = None) -> None:
        self.config = config
        self.frame = frame
        self.geology = GeologyModel(config)
        self.field = GradeField(config, self.geology)

    def generate(self, *, defects: bool = True, truth: bool = True) -> SyntheticDataset:
        """Build the dataset. ``defects=False`` gives the defect-free variant (AC3)."""
        cfg = self.config
        rng = np.random.default_rng(cfg.seed + 2)
        holes = plan_holes(cfg, self.geology)
        logged = log_holes(cfg, holes, self.geology, np.random.default_rng(cfg.seed + 8))
        sampled = sample_holes(cfg, holes, self.geology, self.field, rng)
        samples = sampled.samples
        routine = samples[samples["sample_status"] == ASSAYED].copy()
        routine["batch_id"] = assign_batches(len(routine), cfg.qaqc.batch_size)

        biased: str | None = None
        batches = sorted(routine["batch_id"].unique())
        if defects and cfg.defects.biased_crm_batch > 0:
            biased = str(np.random.default_rng(cfg.seed + 4).choice(batches[3:-3]))
        if biased:  # a laboratory bias affects the whole batch, routine samples included
            hit = routine["batch_id"] == biased
            routine.loc[hit, "cu_pct"] *= 1.0 + cfg.qaqc.biased_cu_fraction
            routine.loc[hit, "au_ppm"] *= 1.0 + cfg.qaqc.biased_au_fraction
        built = build_qc(cfg, routine, np.random.default_rng(cfg.seed + 3), biased_batch=biased)
        qc = built.qc
        routine["sample_id"] = built.routine_ids.reindex(routine.index)
        contaminated: list[str] = []
        if defects:
            contaminated = self._contaminate_blanks(qc, routine, biased)

        samples = samples.join(routine[["sample_id", "batch_id"]])
        samples.loc[routine.index, ["cu_pct", "au_ppm"]] = routine[["cu_pct", "au_ppm"]]  # lab bias
        ns = samples["sample_status"] == NOT_SAMPLED
        samples.loc[ns, "sample_id"] = [
            f"NS-{h}-{f:07.1f}"
            for h, f in zip(samples.loc[ns, "hole_id"], samples.loc[ns, "from_m"], strict=True)
        ]
        samples["batch_id"] = samples["batch_id"].fillna("")
        dates = batch_dates(routine, {h.hole_id: h.drilled_on for h in holes}, cfg)
        for column in ("lab_method", "certificate_no", "received_on", "reported_on"):
            samples[column] = samples["batch_id"].map(dates[column]).fillna("")

        def cell(column: str, decimals: int) -> pd.Series:
            out = _fmt(samples[column], decimals)
            return out.where(~ns, "")

        assay = pd.DataFrame(
            {
                "sample_id": samples["sample_id"],
                "hole_id": samples["hole_id"],
                "from_m": samples["from_m"],
                "to_m": samples["to_m"],
                "cu_pct": cell("cu_pct", 4),
                "au_ppm": cell("au_ppm", 3),
                "batch_id": samples["batch_id"],
                "lab_method": samples["lab_method"],
                "certificate_no": samples["certificate_no"],
                "received_on": samples["received_on"],
                "reported_on": samples["reported_on"],
                "sample_status": samples["sample_status"],
            }
        )
        tables = {
            "collar": pd.DataFrame(
                {
                    "hole_id": [h.hole_id for h in holes],
                    "x_mine": [h.x for h in holes],
                    "y_mine": [h.y for h in holes],
                    "z_rl": [h.z for h in holes],
                    "max_depth": [h.max_depth for h in holes],
                    "hole_type": [h.hole_type for h in holes],
                    "drilled_on": [h.drilled_on.isoformat() for h in holes],
                    "precollar_m": [h.precollar_m for h in holes],
                    "plan_azimuth": [h.plan_azimuth for h in holes],
                    "plan_dip": [h.plan_dip for h in holes],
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
            "assay": assay,
            "lithology": logged.lithology,
            "alteration": logged.alteration,
            "recovery": sampled.recovery,
            "density": sampled.density,
            "seqcu": self._sequential_cu_table(samples, cfg.chemistry.seq_cu_min_cu_pct),
            "multielement": self._multielement_table(samples),
            "qc": qc.assign(cu_pct=_fmt(qc["cu_pct"], 4), au_ppm=_fmt(qc["au_ppm"], 3)),
            "crm": crm_table(cfg),
        }
        disturbance: list[dict[str, Any]] = []
        instruments: dict[str, str] = {}
        if self.frame is not None:
            d = cfg.delivery
            tables["collar"] = deliver_collars(holes, self.frame, d)
            surveyed = deliver_surveys(
                holes, self.frame, d, self.geology, np.random.default_rng(cfg.seed + 11)
            )
            tables["survey"] = surveyed.table
            disturbance, instruments = surveyed.disturbance, surveyed.instruments
        details: dict[str, list[dict[str, Any]]] = {}
        if defects:
            details = inject_defects(
                tables, cfg.defects, np.random.default_rng(cfg.seed + 5), biased_batch=biased
            )
            if biased:
                details[DefectType.BIASED_CRM_BATCH] = [{"batch_id": biased}]
            details[DefectType.BLANK_CONTAMINATION] = [{"sample_id": s} for s in contaminated]
        manifest = {
            "seed": cfg.seed,
            "defect_free": not defects,
            "n_holes": len(holes),
            "n_rc_precollar_holes": sum(h.hole_type == "RCD" for h in holes),
            "n_samples": int((samples["sample_status"] == ASSAYED).sum()),
            "n_unsampled_intervals": int(ns.sum()),
            "n_qc_samples": len(qc),
            "n_batches": len(batches),
            "logging_error_rate": {k: round(v, 4) for k, v in sorted(logged.error_rate.items())},
            "logging_contact_error_rate": {
                k: round(v, 4) for k, v in sorted(logged.contact_error_rate.items())
            },
            "counts": {k: len(v) for k, v in sorted(details.items())},
            "details": dict(sorted(details.items())),
        }
        if self.frame is not None:
            methods = tables["collar"]["survey_method"].value_counts()
            manifest["collar_methods"] = {str(k): int(v) for k, v in sorted(methods.items())}
            kinds = pd.Series(instruments).value_counts()
            manifest["survey_instruments"] = {str(k): int(v) for k, v in sorted(kinds.items())}
            manifest["survey_disturbance"] = disturbance
            manifest["n_survey_disturbance_detectable"] = sum(x["detectable"] for x in disturbance)
        dataset = SyntheticDataset(tables=tables, manifest=manifest)
        dataset.truth_tables = {"true_log": logged.true_log}
        if truth:
            dataset.truth = self._truth_grid()
        return dataset

    @staticmethod
    def _sequential_cu_table(samples: pd.DataFrame, min_cu: float) -> pd.DataFrame:
        """CuT, CuAS and CuCN for oxide and supergene samples with measurable copper."""
        run = samples[
            (samples["sample_status"] == ASSAYED)
            & samples["zone"].isin([OXD, SUP])
            & (samples["cu_pct"] >= min_cu)
        ]
        return pd.DataFrame(
            {
                "sample_id": run["sample_id"],
                "cu_t_pct": _fmt(run["cu_pct"], 4),
                "cu_as_pct": _fmt(run["cu_as_pct"], 4),
                "cu_cn_pct": _fmt(run["cu_cn_pct"], 4),
            }
        ).reset_index(drop=True)

    @staticmethod
    def _multielement_table(samples: pd.DataFrame) -> pd.DataFrame:
        """Mo (ppm) and S (%) of every assayed sample."""
        run = samples[samples["sample_status"] == ASSAYED]
        return pd.DataFrame(
            {
                "sample_id": run["sample_id"],
                "mo_ppm": _fmt(run["mo_ppm"], 1),
                "s_pct": _fmt(run["s_pct"], 3),
            }
        ).reset_index(drop=True)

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
    "TRUTH_TABLE_NAMES",
    "UNIT_CODES",
    "WEATHERING_CODES",
    "SyntheticDataset",
    "SyntheticPorphyryGenerator",
]
