"""QC inserts (CRMs, blanks, three duplicate types) numbered blind in the routine ticket book.

A laboratory sees one sequence of sample tickets. QC samples take their ticket number from the
same book as the routine core samples, at random positions, so their ids give nothing away. Only
the QC table (kept by the project) says which tickets are QC, and the ``preceding_sample_id`` of a
blank or CRM is the routine sample that really was processed just before it.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig

DUPLICATE_TYPES = ("field", "coarse", "pulp")
QC_COLUMNS = [
    "sample_id",
    "batch_id",
    "qc_type",
    "duplicate_type",
    "crm_id",
    "parent_sample_id",
    "preceding_sample_id",
    "cu_pct",
    "au_ppm",
]


@dataclass(frozen=True)
class QcBuild:
    """The QC table plus the final ticket id of every routine sample (keyed by its row label)."""

    qc: pd.DataFrame
    routine_ids: pd.Series


def assign_batches(n_samples: int, batch_size: int) -> list[str]:
    """Batch id of each sample, in drilling order, ``batch_size`` samples per batch.

    A trailing remainder shorter than half a batch joins the previous batch, so every batch is large
    enough to carry its full set of QC inserts.
    """
    ids = [i // batch_size for i in range(n_samples)]
    if n_samples > batch_size and n_samples % batch_size < batch_size / 2:
        last = (n_samples - 1) // batch_size
        ids = [min(i, last - 1) for i in ids]
    return [f"B{i + 1:04d}" for i in ids]


def crm_table(cfg: SyntheticConfig) -> pd.DataFrame:
    """The certified reference materials as a table."""
    return pd.DataFrame([c.model_dump() for c in cfg.qaqc.crms])


def batch_dates(
    routine: pd.DataFrame, drilled: dict[str, date], cfg: SyntheticConfig
) -> pd.DataFrame:
    """Laboratory received and reported dates and certificate number of every batch.

    A batch is received 10 days after its last hole was drilled and reported 18 days later.
    """
    rows = []
    for no, (batch_id, b) in enumerate(routine.groupby("batch_id", sort=True), start=1):
        last = max(drilled[h] for h in b["hole_id"].unique())
        received = last + timedelta(days=10)
        reported = received + timedelta(days=18)
        rows.append(
            {
                "batch_id": batch_id,
                "lab_method": cfg.qaqc.lab_method,
                "certificate_no": f"LFN-{reported.year}-{no:04d}",
                "received_on": received.isoformat(),
                "reported_on": reported.isoformat(),
            }
        )
    return pd.DataFrame(rows).set_index("batch_id")


def build_qc(
    cfg: SyntheticConfig,
    routine: pd.DataFrame,
    rng: np.random.Generator,
    *,
    biased_batch: str | None,
) -> QcBuild:
    """Create QC inserts for every batch and number routine and QC samples from one ticket book.

    ``routine`` holds the assayed routine samples in drilling order (``batch_id``, ``cu_pct``,
    ``au_ppm``; the biased batch is already biased). The biased batch's CRMs carry the same bias.
    """
    q, g = cfg.qaqc, cfg.grade
    rows: list[dict[str, object]] = []
    routine_ids: dict[object, str] = {}
    ticket = 0

    def next_ticket() -> str:
        nonlocal ticket
        ticket += 1
        return f"S{ticket:06d}"

    for batch_no, (batch_id, batch) in enumerate(routine.groupby("batch_id", sort=True)):
        labels = list(batch.index)
        cu = batch["cu_pct"].to_numpy()
        n = len(labels)
        crms = [
            q.crms[(batch_no * q.crm_per_batch + k) % len(q.crms)] for k in range(q.crm_per_batch)
        ]
        dup_kinds = [
            kind
            for kind, count in zip(
                DUPLICATE_TYPES,
                (
                    q.field_duplicates_per_batch,
                    q.coarse_duplicates_per_batch,
                    q.pulp_duplicates_per_batch,
                ),
                strict=True,
            )
            for _ in range(count)
        ]
        # insertion points: QC item k is processed right after routine sample ``slot[k]``
        n_qc = len(crms) + q.blank_per_batch + len(dup_kinds)
        slots = [int(np.argmax(cu))]  # the first blank follows the batch's highest-grade sample
        pool = [i for i in range(n) if i != slots[0]]
        slots += [int(s) for s in rng.choice(pool, size=n_qc - 1, replace=False)]
        order = [
            ("blank", 0),
            *[("crm", k) for k in range(len(crms))],
            *[("blank", k) for k in range(1, q.blank_per_batch)],
            *[("duplicate", k) for k in range(len(dup_kinds))],
        ]
        after: dict[int, list[tuple[str, int]]] = {}
        for slot, item in zip(slots, order, strict=True):
            after.setdefault(slot, []).append(item)
        parents = _pick_parents(cu, len(dup_kinds), rng, exclude=set())
        bias_cu = q.biased_cu_fraction if batch_id == biased_batch else 0.0
        bias_au = q.biased_au_fraction if batch_id == biased_batch else 0.0
        for position, label in enumerate(labels):
            routine_ids[label] = next_ticket()
            for kind, k in after.get(position, []):
                qc_id = next_ticket()
                base = {
                    "sample_id": qc_id,
                    "batch_id": batch_id,
                    "qc_type": kind,
                    "duplicate_type": "",
                    "crm_id": "",
                    "parent_sample_id": "",
                    "preceding_sample_id": routine_ids[label],
                }
                if kind == "crm":
                    crm = crms[k]
                    base.update(
                        crm_id=crm.crm_id,
                        cu_pct=crm.cu_cert * (1 + bias_cu)
                        + rng.normal(0, q.crm_scatter_fraction * crm.cu_sd),
                        au_ppm=crm.au_cert * (1 + bias_au)
                        + rng.normal(0, q.crm_scatter_fraction * crm.au_sd),
                    )
                elif kind == "blank":
                    base.update(
                        cu_pct=g.cu_dl * rng.uniform(1.0, 2.2),
                        au_ppm=g.au_dl * rng.uniform(1.0, 1.8),
                    )
                else:
                    base.update(
                        _duplicate_values(cfg, batch.iloc[parents[k]], dup_kinds[k], rng),
                        duplicate_type=dup_kinds[k],
                        preceding_sample_id="",
                        parent_sample_id=f"@{labels[parents[k]]}",  # resolved below
                    )
                rows.append(base)
    qc = pd.DataFrame(rows)
    ids = pd.Series(routine_ids)
    # blanks and CRMs are blind-numbered; resolve duplicate parents to final ticket ids
    is_dup = qc["qc_type"] == "duplicate"
    qc.loc[is_dup, "parent_sample_id"] = [
        ids[_label(p)] for p in qc.loc[is_dup, "parent_sample_id"]
    ]
    return QcBuild(qc=qc[QC_COLUMNS], routine_ids=ids)


def _label(token: str) -> object:
    """Row label stored in a ``@``-prefixed placeholder (row labels are integers)."""
    return int(token[1:])


def _pick_parents(cu: np.ndarray, n: int, rng: np.random.Generator, exclude: set[int]) -> list[int]:
    """Duplicate parents: mineralised samples when there are enough, else any."""
    mineralised = [i for i in range(len(cu)) if cu[i] >= 0.1 and i not in exclude]
    pool = mineralised if len(mineralised) >= n else [i for i in range(len(cu)) if i not in exclude]
    return [int(i) for i in rng.choice(pool, size=n, replace=False)]


def _duplicate_values(
    cfg: SyntheticConfig, parent: pd.Series, kind: str, rng: np.random.Generator
) -> dict[str, float]:
    q, g = cfg.qaqc, cfg.grade
    sd = {
        "field": q.field_duplicate_sd,
        "coarse": q.coarse_duplicate_sd,
        "pulp": q.pulp_duplicate_sd,
    }[kind]
    return {
        "cu_pct": max(
            parent["cu_pct"] * np.exp(rng.normal(0, sd)) + rng.normal(0, 0.3 * g.cu_dl), g.cu_dl
        ),
        "au_ppm": max(
            parent["au_ppm"] * np.exp(rng.normal(0, sd)) + rng.normal(0, 0.3 * g.au_dl), g.au_dl
        ),
    }
