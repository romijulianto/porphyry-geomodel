"""Write a synthetic dataset: CSV tables and manifest to ``raw``, the true field to ``truth``."""

import json
from pathlib import Path

import numpy as np

from porphyry_geomodel.infrastructure.synthetic.generator import (
    TABLE_NAMES,
    TRUTH_TABLE_NAMES,
    SyntheticDataset,
)

# Certified values and SDs are small numbers (a Cu SD of 0.006 %): two decimals would turn them
# into 0.01 and distort the QA/QC control limits. ``repr`` precision keeps them exact.
EXACT_TABLES = frozenset({"crm"})


def write_dataset(dataset: SyntheticDataset, raw_dir: Path, truth_dir: Path | None) -> None:
    """Write deterministic files (LF endings, fixed decimals, exact CRM values) so the same seed gives equal bytes."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    # The flat assay table of the earlier layout is replaced by sample, dispatch and result. A stale
    # file left beside them would make the repository read the old layout (ADR-0031).
    (raw_dir / "assay.csv").unlink(missing_ok=True)
    for name in TABLE_NAMES:
        dataset.tables[name].to_csv(
            raw_dir / f"{name}.csv",
            index=False,
            float_format=None if name in EXACT_TABLES else "%.2f",
            lineterminator="\n",
        )
    (raw_dir / "manifest.json").write_text(
        json.dumps(dataset.manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if dataset.truth and truth_dir is not None:
        truth_dir.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(truth_dir / "true_field.npz", **dataset.truth)
    if truth_dir is not None:
        for name in TRUTH_TABLE_NAMES:
            if name in dataset.truth_tables:
                truth_dir.mkdir(parents=True, exist_ok=True)
                dataset.truth_tables[name].to_csv(
                    truth_dir / f"{name}.csv", index=False, float_format="%.2f", lineterminator="\n"
                )
