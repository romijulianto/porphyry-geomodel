"""Key numbers of the run, read from the files the pipeline wrote (nothing is hard-coded)."""

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StatementLine:
    """One row of the headline statement: inside the pit shell, above the NSR cut-off."""

    met_domain: str
    resource_class: str
    tonnes_mt: float
    cu_pct: float
    au_gpt: float
    cueq_pct: float
    nsr_usd_t: float
    cu_kt: float
    au_koz: float


@dataclass(frozen=True)
class SiteFacts:
    """Numbers shown on the landing page; ``None`` where a step has not produced its output."""

    n_holes: int | None = None
    n_samples: int | None = None
    n_qc_samples: int | None = None
    n_defect_types: int | None = None
    n_defects: int | None = None
    n_composites: int | None = None
    lithology_agreement_pct: float | None = None
    holdout_agreement_pct: float | None = None
    true_accuracy_pct: float | None = None
    cu_rmse_ok: float | None = None
    cu_rmse_nn: float | None = None
    au_rmse_ok: float | None = None
    au_rmse_nn: float | None = None
    mean_gate_passed: int | None = None
    mean_gate_total: int | None = None
    mean_gate_max_abs_pct: float | None = None
    targets_auc: float | None = None
    targets_auc_without_contact: float | None = None
    flagged_batches: tuple[str, ...] = ()
    contaminated_blanks: int | None = None
    statement: tuple[StatementLine, ...] = ()


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def collect_facts(raw_dir: Path, processed_dir: Path, outputs_dir: Path) -> SiteFacts:
    """Read the manifest, model, validation, resource and QA/QC outputs that exist."""
    manifest = _json(raw_dir / "manifest.json")
    counts = manifest.get("counts", {})
    assert isinstance(counts, dict)
    model = _json(outputs_dir / "model" / "model_validation.json")
    lith = model.get("lithology", {}) if model else {}
    hold = model.get("holdout") or {}
    audit = model.get("audit") or {}
    val = _json(outputs_dir / "estimation" / "validation.json")
    cu_ok = cu_nn = au_ok = au_nn = None
    for t in val.get("truth", []):  # type: ignore[attr-defined]
        if t["domain"] == "ALL" and t.get("resource_class", "all") == "all":
            m = t["metrics"]
            if t["element"] == "cu":
                cu_ok, cu_nn = m["ok"]["rmse"], m["nn"]["rmse"]
            else:
                au_ok, au_nn = m["ok"]["rmse"], m["nn"]["rmse"]
    gated = [m for m in val.get("mean_checks", []) if m.get("gated")]  # type: ignore[attr-defined]
    qaqc = _json(outputs_dir / "qaqc" / "qaqc_summary.json")
    return SiteFacts(
        n_holes=manifest.get("n_holes"),  # type: ignore[arg-type]
        n_samples=manifest.get("n_samples"),  # type: ignore[arg-type]
        n_qc_samples=manifest.get("n_qc_samples"),  # type: ignore[arg-type]
        n_defect_types=len(counts) or None,
        n_defects=sum(counts.values()) or None,
        n_composites=_count_rows(processed_dir / "composites.csv"),
        lithology_agreement_pct=_pct(lith.get("fraction")),  # type: ignore[attr-defined]
        holdout_agreement_pct=_pct(hold.get("fraction")),
        true_accuracy_pct=_pct(audit.get("lithology_accuracy")),
        cu_rmse_ok=cu_ok,
        cu_rmse_nn=cu_nn,
        au_rmse_ok=au_ok,
        au_rmse_nn=au_nn,
        mean_gate_passed=sum(1 for m in gated if m["passed"]) if gated else None,
        mean_gate_total=len(gated) or None,
        mean_gate_max_abs_pct=(100 * max(abs(m["ok_vs_nn"]) for m in gated) if gated else None),
        targets_auc=_auc(outputs_dir / "targets" / "targeting_report.md"),
        targets_auc_without_contact=_auc(
            outputs_dir / "targets" / "targeting_report.md", without_contact=True
        ),
        flagged_batches=tuple(qaqc.get("flagged_batches", [])),  # type: ignore[attr-defined]
        contaminated_blanks=len(qaqc["contaminated_blanks"])
        if "contaminated_blanks" in qaqc
        else None,
        statement=_statement(outputs_dir / "estimation" / "resource_statement.csv"),
    )


def _pct(value: object) -> float | None:
    return round(100 * float(value), 1) if isinstance(value, int | float) else None  # type: ignore[arg-type]


def _count_rows(path: Path) -> int | None:
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as fh:
        return max(0, sum(1 for _ in fh) - 1)


def _auc(path: Path, *, without_contact: bool = False) -> float | None:
    if not path.exists():
        return None
    label = "without the drilling-derived contact layer" if without_contact else "ROC AUC"
    m = re.search(rf"{label} = ([0-9.]+)", path.read_text(encoding="utf-8"))
    return float(m.group(1)) if m else None


def _statement(path: Path) -> tuple[StatementLine, ...]:
    if not path.exists():
        return ()
    with path.open(newline="", encoding="utf-8") as fh:
        return tuple(
            StatementLine(
                r["met_domain"],
                r["class"],
                float(r["tonnes"]) / 1e6,
                float(r["cu_pct"]),
                float(r["au_gpt"]),
                float(r["cueq_pct"]),
                float(r["nsr_usd_t"]),
                float(r["cu_kt"]),
                float(r["au_koz"]),
            )
            for r in csv.DictReader(fh)
        )
