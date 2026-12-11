"""File stores of the model outputs under ``outputs/model``."""

import csv
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.build_geological_model import (
    Agreement,
    FaultSensitivityRow,
    ModelValidation,
)
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.structural import LITHOLOGY_CODES, StructuralInputs
from porphyry_geomodel.infrastructure.interop.block_csv import read_block_csv, write_block_csv


def _pct(v: float) -> str:
    return "n/a" if v != v else f"{100 * v:.2f} %"


def _agreement_rows(name: str, a: Agreement | None) -> list[str]:
    if a is None:
        return []
    per = ", ".join(f"{k} {_pct(v)}" for k, v in a.per_unit.items())
    return [f"| {name} | {a.n} | {_pct(a.fraction)} | {per} |"]


class FileModelReportStore:
    """``model_validation.json``, ``model_report.md`` and the contact/orientation CSVs."""

    def __init__(
        self, directory: Path, min_agreement: float = 0.9, min_stock_f1: float = 0.0
    ) -> None:
        """Write below ``directory``; the AC7 and stock F1 (AC74) thresholds go in the report."""
        self._dir = directory
        self._min = min_agreement
        self._min_f1 = min_stock_f1

    def save(self, report: object, inputs: StructuralInputs) -> None:
        """Persist the validation and the structural input data."""
        assert isinstance(report, ModelValidation)
        self._dir.mkdir(parents=True, exist_ok=True)
        (self._dir / "model_validation.json").write_text(
            json.dumps(asdict(report), indent=2, sort_keys=True, default=float) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        data = self._dir / "structural_inputs"
        data.mkdir(exist_ok=True)
        for sd in (inputs.host, inputs.stock, inputs.dyke_lower, inputs.dyke_upper):
            if sd is None:
                continue
            for kind, arr, cols in (
                ("points", sd.points, ["x", "y", "z"]),
                ("orientations", sd.orientations, ["x", "y", "z", "gx", "gy", "gz"]),
            ):
                with (data / f"{sd.name.lower()}_{kind}.csv").open(
                    "w", newline="", encoding="utf-8"
                ) as fh:
                    w = csv.writer(fh, lineterminator="\n")
                    w.writerow(cols)
                    w.writerows([[f"{v:.4f}" for v in row] for row in arr])
        (self._dir / "model_report.md").write_text(
            self._markdown(report), encoding="utf-8", newline="\n"
        )

    def _stock_gate(self, v: ModelValidation) -> list[str]:
        """The stock geometry gate (spec 004 AC74), measured against the synthetic truth."""
        f1 = v.audit.get("POR_f1")
        if f1 is None:
            return []
        passed = f1 >= self._min_f1
        return [
            f"- Stock geometry (F1 of the modelled against the true stock >= {self._min_f1:.2f}): "
            f"{'PASS' if passed else 'FAIL'} (F1 {f1:.3f}, IoU {v.audit.get('POR_iou', float('nan')):.3f}, "
            f"precision {v.audit.get('POR_precision', float('nan')):.3f}, recall "
            f"{v.audit.get('POR_recall', float('nan')):.3f}; synthetic data only)"
        ]

    @staticmethod
    def _fault_lines(v: ModelValidation) -> list[str]:
        f = v.fault
        if not f:
            return []
        line = f"- Fault: {f.get('source')}"
        if "dip_deg" in f:
            line += (
                f"; dip {float(f['dip_deg']):.1f} deg toward N{float(f['dip_azimuth_deg']):.0f}, "  # type: ignore[arg-type]
                f"throw {float(f['throw_m']):.1f} m"  # type: ignore[arg-type]
            )
            if "throw_se_m" in f:
                line += f" (standard error {float(f['throw_se_m']):.1f} m)"  # type: ignore[arg-type]
        if f.get("reason"):
            line += f". Evidence: {f['reason']}"
        if f.get("note"):
            line += f" ({f['note']})"
        return [line + "."]

    @staticmethod
    def _topography_lines(v: ModelValidation) -> list[str]:
        """Where the ground surface came from and how the collars sit on it (spec 005 AC84)."""
        if not v.topography:
            return []
        line = f"- Topography: {v.topography}"
        c = v.collar_vs_dtm
        if c:
            line += (
                f". Collar RL minus DTM over {int(c['n'])} collars: mean {c['mean_m']:+.2f} m, "
                f"RMS {c['rms_m']:.2f} m, largest {c['max_abs_m']:.2f} m (the collars check the "
                "DTM; they do not draw the ground)"
            )
        return [line + "."]

    @staticmethod
    def _truth_section(v: ModelValidation) -> list[str]:
        """Agreement restated against the true geology (synthetic data only)."""
        if v.lithology_vs_truth is None:
            return []
        lines = [
            "## Agreement against the true geology (synthetic data only)",
            "",
            "The logs carry logging errors near contacts, so agreement with the logs is not",
            "agreement with the geology. The same checks, restated against the true geology",
            "written by the generator (the stock phases and the breccia count as the stock):",
            "",
            "| Test | Composites | Agreement | By true unit |",
            "|---|---:|---:|---|",
            *_agreement_rows("Lithology, all holes", v.lithology_vs_truth),
            *_agreement_rows(f"Lithology, {v.n_holdout_holes} held-out holes", v.holdout_vs_truth),
            *_agreement_rows("Weathering zone, all holes", v.weathering_vs_truth),
            "",
            "Share of composites whose logged code differs from the true one: "
            + ", ".join(f"{k} {_pct(x)}" for k, x in sorted(v.log_vs_truth.items())),
            "",
        ]
        return lines

    def _markdown(self, v: ModelValidation) -> str:
        passed = v.lithology.fraction >= self._min
        lines = [
            "# Geological model validation (synthetic, fictional deposit)",
            "",
            f"- Holes used: {v.n_holes}; contacts picked: {v.n_contacts}",
            f"- AC7 (lithology agreement at composites >= {self._min:.0%}): "
            f"{'PASS' if passed else 'FAIL'} ({_pct(v.lithology.fraction)})",
            *self._stock_gate(v),
            *self._fault_lines(v),
            *self._topography_lines(v),
            "",
            "| Test | Composites | Agreement | By logged unit |",
            "|---|---:|---:|---|",
            *_agreement_rows("Lithology, all holes (honours the data)", v.lithology),
            *_agreement_rows(f"Lithology, {v.n_holdout_holes} held-out holes", v.holdout),
            *_agreement_rows("Weathering zone, all holes", v.weathering),
            "",
            *self._truth_section(v),
            "The first row is a consistency check: the model is built from the same logs. The",
            "held-out row refits the model without every fifth hole and tests it on those holes.",
            "",
        ]
        if v.audit:
            lines += ["## Accuracy against the true synthetic geometry (measurement only)", ""]
            lines += ["| Figure | Value |", "|---|---:|"]
            lines += [f"| {k} | {x:.3f} |" for k, x in sorted(v.audit.items())]
            lines.append("")
        lines += ["## Confusion (logged unit to predicted unit)", ""]
        for logged in LITHOLOGY_CODES:
            row = v.lithology.confusion.get(logged)
            if row:
                lines.append(
                    f"- {logged}: " + ", ".join(f"{k} {n}" for k, n in sorted(row.items()))
                )
        return "\n".join(lines) + "\n"


class FileFaultSensitivityWriter:
    """``fault_sensitivity.csv`` and ``fault_sensitivity.md`` (spec 004 AC73)."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/model``)."""
        self._dir = directory

    def write(self, rows: Sequence[FaultSensitivityRow]) -> None:
        """One row per fault variant: the plane, the agreement with logs and truth, the audit."""
        self._dir.mkdir(parents=True, exist_ok=True)
        keys = (
            "lithology_accuracy",
            "lithology_accuracy_near_fault",
            "VCL_f1_near_fault",
            "POR_f1",
        )
        header = ["variant", "dip_deg", "dip_azimuth_deg", "throw_m", "lithology_vs_logs",
                  "lithology_vs_truth", *keys]  # fmt: skip
        table = []
        for r in rows:
            dip = az = throw = float("nan")
            if r.surface is not None:
                n = np.array(r.surface.normal)
                dip = float(np.degrees(np.arccos(np.clip(n[2], -1.0, 1.0))))
                az = float(np.degrees(np.arctan2(n[0], n[1])) % 360.0)
                throw = r.surface.throw_m
            table.append(
                [
                    r.variant,
                    dip,
                    az,
                    throw,
                    r.lithology_vs_logs,
                    r.lithology_vs_truth,
                    *(r.audit.get(k, float("nan")) for k in keys),
                ]
            )
        with (self._dir / "fault_sensitivity.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows([[row[0], *(f"{v:.4f}" for v in row[1:])] for row in table])
        lines = [
            "# Fault position sensitivity (synthetic, fictional deposit)",
            "",
            "The model is rebuilt with the interpreted fault shifted one parameter at a time, and "
            "without a fault. Agreement with the logs is what a modeller can measure; the other "
            "columns are measured against the generator's true geology (synthetic data only), on "
            "points within 100 m of the holes and, for the near-fault columns, also within 50 m "
            "of the true fault plane. The true fault is never an input to the model.",
            "",
            "| Variant | Dip (deg) | Throw (m) | Lithology vs logs | vs truth | Accuracy, all | "
            "Accuracy near the fault | Host-unit F1 near the fault | Stock F1 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row in table:
            lines.append(
                f"| {row[0]} | {_f(row[1], 1)} | {_f(row[3], 1)} | {_pct(row[4])} | "
                f"{_pct(row[5])} | {_pct(row[6])} | {_pct(row[7])} | {_f(row[8], 3)} | "
                f"{_f(row[9], 3)} |"
            )
        (self._dir / "fault_sensitivity.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )


def _f(v: float, digits: int) -> str:
    return "n/a" if v != v else f"{v:.{digits}f}"


class FileBlockModelStore:
    """Block model CSV and JSON metadata, and surfaces as ``.npz`` (vertices, faces)."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory``."""
        self._dir = directory

    def save(self, model: BlockModel, surfaces: Sequence[SurfaceMesh]) -> list[Path]:
        """Write ``block_model.csv``, ``block_model.json`` and ``surfaces/*.npz``."""
        self._dir.mkdir(parents=True, exist_ok=True)
        d = model.definition
        meta = {
            "name": model.name,
            "crs": "local mine grid (axis-aligned, rotation 0; RL = elevation + 1000 m)",
            "origin_lower_corner": [d.x0, d.y0, d.z0],
            "block_size": [d.dx, d.dy, d.dz],
            "n_blocks_xyz": [d.nx, d.ny, d.nz],
            "rotation_deg": model.rotation_deg,
            "n_blocks_total": d.n_blocks,
            "n_blocks_in_ground": int(model.in_ground.sum()),
            "volume_by_lithology_m3": model.volume_by_lithology(),
            "columns": "xc,yc,zc,dx,dy,dz,lith,weath,lith_code,weath_code,domain_code",
            "domain_code": "lith_code * 4 + weath_code; lith: AND VCL POR DYK; weath: LCH OXD SUP HYP",
        }
        files = [self._dir / "block_model.csv", self._dir / "block_model.json"]
        write_block_csv(model, files[0])
        files[1].write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
        out = self._dir / "surfaces"
        out.mkdir(exist_ok=True)
        for mesh in surfaces:
            path = out / f"{mesh.name}.npz"
            np.savez_compressed(path, vertices=mesh.vertices, faces=mesh.faces)
            files.append(path)
        return files


def load_surfaces(directory: Path) -> tuple[SurfaceMesh, ...]:
    """Read the surfaces written by ``FileBlockModelStore`` (sorted by name)."""
    meshes = []
    for path in sorted((directory / "surfaces").glob("*.npz")):
        with np.load(path) as z:
            meshes.append(SurfaceMesh(path.stem, z["vertices"], z["faces"].astype(np.int64)))
    return tuple(meshes)


class FileModelArtifacts:
    """``ModelArtifacts`` reading ``block_model.csv`` and ``surfaces/*.npz`` of a directory."""

    def __init__(self, directory: Path) -> None:
        """Read from ``directory``."""
        self._dir = directory

    @property
    def directory(self) -> Path:
        """The model directory."""
        return self._dir

    def load(self) -> tuple[BlockModel | None, tuple[SurfaceMesh, ...]]:
        """The block model (``None`` when not built) and the surfaces."""
        csv = self._dir / "block_model.csv"
        blocks = read_block_csv(csv) if csv.exists() else None
        return blocks, load_surfaces(self._dir)
