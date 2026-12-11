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


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


@dataclass(frozen=True)
class TypeDetection:
    """One injected defect type: how many were injected and how many the run's rules found."""

    defect_type: str
    injected: int
    detected: int


@dataclass(frozen=True)
class InjectedDetection:
    """Detection of the defects the generator injected, by rules written for those types.

    This is a check of the rules against the cases they were written for: it says nothing about
    defects of other kinds (the blind set measures that).
    """

    by_type: tuple[TypeDetection, ...]

    @property
    def n_injected(self) -> int:
        """Defects injected."""
        return sum(t.injected for t in self.by_type)

    @property
    def n_detected(self) -> int:
        """Defects found."""
        return sum(t.detected for t in self.by_type)

    @property
    def n_types(self) -> int:
        """Defect types injected."""
        return sum(1 for t in self.by_type if t.injected)

    @property
    def all_found(self) -> bool:
        """True when every injected defect was found."""
        return self.n_injected > 0 and self.n_detected == self.n_injected

    def statement(self) -> str:
        """The claim, as the run supports it."""
        kind = _plural(self.n_types, "type")
        n = self.n_injected
        lead = "all" if self.all_found else f"{self.n_detected} of"
        noun = "defect" if n == 1 else "defects"
        return f"{lead} {n} injected {noun} of {kind} found by rules written for those types"


@dataclass(frozen=True)
class BlindResult:
    """The blind defect set of the same run: defects of types the rules were not written for."""

    n_detected: int
    n_injected: int
    false_positives: int
    n_types: int
    run: str | None = None

    @property
    def recall_pct(self) -> int:
        """Share found, rounded to a whole percent."""
        return round(100 * self.n_detected / self.n_injected) if self.n_injected else 0

    def statement(self) -> str:
        """The claim, as the run supports it."""
        return (
            f"blind set: {self.n_detected} of {self.n_injected} found ({self.recall_pct} %), "
            f"{_plural(self.false_positives, 'false positive')}"
        )


@dataclass(frozen=True)
class SiteFacts:
    """Numbers shown on the landing page; ``None`` where a step has not produced its output."""

    n_holes: int | None = None
    n_samples: int | None = None
    n_qc_samples: int | None = None
    detection: InjectedDetection | None = None
    blind: BlindResult | None = None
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


#: Defect types that the QA/QC review reports instead of the validator: type to the key of
#: ``qaqc_summary.json`` that lists what was flagged, and the manifest key that names the case.
QAQC_CHANNELS: dict[str, tuple[str, str]] = {
    "biased_crm_batch": ("flagged_batches", "batch_id"),
    "blank_contamination": ("contaminated_blanks", "sample_id"),
    "crm_mislabel": ("mislabels", "sample_id"),
}


def _normalise(run: str) -> str:
    return run.replace("\\", "/")


def _same_run(a: str, b: str) -> bool:
    a, b = _normalise(a), _normalise(b)
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def _detection(manifest: dict[str, object], outputs_dir: Path) -> InjectedDetection | None:
    """Match every injected defect of the manifest to what this run's checks reported.

    A validator type is found when the validator raised an issue **of the same type** on the
    hole (hole-level defects) or on the sample (sample-level defects) the manifest names. A QA/QC
    type is found when the QA/QC summary lists its batch or sample.
    """
    details = manifest.get("details")
    if not isinstance(details, dict) or not details:
        return None
    issues: set[tuple[str, str]] = set()
    path = outputs_dir / "validation" / "issues.csv"
    if path.exists():
        with path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                issues.add((row["defect_type"], row["hole_id"]))
                issues.add((row["defect_type"], row["key"]))
    qaqc = _json(outputs_dir / "qaqc" / "qaqc_summary.json")
    by_type = []
    for defect_type, cases in sorted(details.items()):
        found = 0
        for case in cases:
            if defect_type in QAQC_CHANNELS:
                channel, field = QAQC_CHANNELS[defect_type]
                flagged = qaqc.get(channel, [])
                ids = {x["sample_id"] if isinstance(x, dict) else x for x in flagged}  # type: ignore[attr-defined,union-attr]
                found += case.get(field) in ids
            else:
                found += any(
                    (defect_type, case[k]) in issues for k in ("sample_id", "hole_id") if k in case
                )
        by_type.append(TypeDetection(defect_type, len(cases), found))
    return InjectedDetection(tuple(by_type))


def _blind(outputs_dir: Path, run: str | None) -> BlindResult | None:
    """The blind-set result of ``pgm blind``, only when it was run for the same configuration."""
    data = _json(outputs_dir / "blind" / "blind_recall.json")
    if not data:
        return None
    blind_run = data.get("run")
    if run is not None and (not isinstance(blind_run, str) or not _same_run(blind_run, run)):
        return None
    by_type = data.get("by_type", {})
    return BlindResult(
        int(data["n_detected"]),  # type: ignore[call-overload]
        int(data["n_injected"]),  # type: ignore[call-overload]
        int(data["false_positives"]),  # type: ignore[call-overload]
        len(by_type) if isinstance(by_type, dict) else 0,
        blind_run if isinstance(blind_run, str) else None,
    )


def collect_facts(
    raw_dir: Path, processed_dir: Path, outputs_dir: Path, run: str | None = None
) -> SiteFacts:
    """Read the manifest, model, validation, resource and QA/QC outputs that exist.

    ``run`` names the configuration that builds the site; a blind-set result written for another
    configuration is left out (both numbers on the page must come from one run).
    """
    manifest = _json(raw_dir / "manifest.json")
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
        detection=_detection(manifest, outputs_dir),
        blind=_blind(outputs_dir, run),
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
