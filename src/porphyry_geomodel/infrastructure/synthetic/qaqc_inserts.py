"""QC inserts (CRMs, blanks, field duplicates) grouped in analytical batches."""

import numpy as np
import pandas as pd

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig


def assign_batches(n_samples: int, batch_size: int) -> list[str]:
    """Batch id of each sample, in drilling order, ``batch_size`` samples per batch."""
    return [f"B{i // batch_size + 1:04d}" for i in range(n_samples)]


def crm_table(cfg: SyntheticConfig) -> pd.DataFrame:
    """The certified reference materials as a table."""
    return pd.DataFrame([c.model_dump() for c in cfg.qaqc.crms])


def build_qc(
    cfg: SyntheticConfig,
    samples: pd.DataFrame,
    rng: np.random.Generator,
    *,
    biased_batch: str | None,
) -> pd.DataFrame:
    """Create QC inserts for every batch; the optional biased batch gets biased CRM results."""
    q, g = cfg.qaqc, cfg.grade
    rows: list[dict[str, object]] = []
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"Q{counter:06d}"

    for batch_no, (batch_id, batch) in enumerate(samples.groupby("batch_id", sort=True)):
        ids = batch["sample_id"].to_numpy()
        cu = batch["cu_pct"].to_numpy()
        for k in range(q.crm_per_batch):
            crm = q.crms[(batch_no * q.crm_per_batch + k) % len(q.crms)]
            bias_cu = q.biased_cu_fraction if batch_id == biased_batch else 0.0
            bias_au = q.biased_au_fraction if batch_id == biased_batch else 0.0
            rows.append(
                {
                    "sample_id": next_id(),
                    "batch_id": batch_id,
                    "qc_type": "crm",
                    "crm_id": crm.crm_id,
                    "parent_sample_id": "",
                    "preceding_sample_id": rng.choice(ids),
                    "cu_pct": crm.cu_cert * (1 + bias_cu)
                    + rng.normal(0, q.crm_scatter_fraction * crm.cu_sd),
                    "au_ppm": crm.au_cert * (1 + bias_au)
                    + rng.normal(0, q.crm_scatter_fraction * crm.au_sd),
                }
            )
        for k in range(q.blank_per_batch):
            # The first blank follows the highest-grade sample of the batch (carry-over test).
            preceding = ids[int(np.argmax(cu))] if k == 0 else rng.choice(ids)
            rows.append(
                {
                    "sample_id": next_id(),
                    "batch_id": batch_id,
                    "qc_type": "blank",
                    "crm_id": "",
                    "parent_sample_id": "",
                    "preceding_sample_id": preceding,
                    "cu_pct": g.cu_dl * rng.uniform(1.0, 2.2),
                    "au_ppm": g.au_dl * rng.uniform(1.0, 1.8),
                }
            )
        for parent in rng.choice(ids, size=q.duplicate_per_batch, replace=False):
            parent_row = batch.loc[batch["sample_id"] == parent].iloc[0]
            rows.append(
                {
                    "sample_id": next_id(),
                    "batch_id": batch_id,
                    "qc_type": "duplicate",
                    "crm_id": "",
                    "parent_sample_id": parent,
                    "preceding_sample_id": "",
                    "cu_pct": max(
                        parent_row["cu_pct"] * np.exp(rng.normal(0, q.duplicate_sd))
                        + rng.normal(0, 1.5 * g.cu_dl),
                        g.cu_dl,
                    ),
                    "au_ppm": max(
                        parent_row["au_ppm"] * np.exp(rng.normal(0, q.duplicate_sd))
                        + rng.normal(0, 1.5 * g.au_dl),
                        g.au_dl,
                    ),
                }
            )
    return pd.DataFrame(rows)
