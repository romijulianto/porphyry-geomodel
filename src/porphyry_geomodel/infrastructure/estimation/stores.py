"""File stores of the estimation step: graded block model, variogram models, true field."""

import csv
import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import DuplicatePairs, FittedVariogram
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.infrastructure.estimation.variogram_charts import plot_variograms
from porphyry_geomodel.infrastructure.estimation.variogram_export import (
    PRINCIPAL_HEADER,
    principal_columns,
    write_exports,
)
from porphyry_geomodel.infrastructure.interop.block_csv import read_block_csv, write_block_csv

Array = NDArray[np.float64]

CLASS_LEGEND = "class_code: 0 Unclassified, 1 Inferred, 2 Indicated, 3 Measured (illustrative)"
ESTIMATE_COLUMNS = (
    "cu_ok (Cu %), au_ok (Au g/t): ordinary kriging at block support; cu_kvar, au_kvar: kriging "
    "variance; cu_slope, au_slope: slope of regression; n_samples, n_holes, hole_dist_m: "
    "neighbourhood support of the Cu estimate; cu_ke: Cu kriging efficiency; nearest_m: 3D "
    "distance from the parent cell to the nearest composite; range_ratio: distance to the "
    "nearest composite in the first-structure Cu ellipsoid metric (1 = on it); class_code; "
    "est_domain: index of "
    "POR_HYP HALO_PROX HALO_HYP SUPERGENE OXIDE LEACHED WASTE"
)


class FileGradeBlockStore:
    """``block_model.csv`` / ``block_model.json`` of the model directory, with grade columns."""

    def __init__(self, directory: Path) -> None:
        """Read and write below ``directory`` (``outputs/model``)."""
        self._dir = directory

    def load(self) -> BlockModel:
        """The block model (with its grade columns if the estimation step already ran)."""
        path = self._dir / "block_model.csv"
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run 'pgm blockmodel' first")
        return read_block_csv(path)

    def save(self, model: BlockModel, notes: dict[str, object] | None = None) -> None:
        """Rewrite the CSV with the ``extra`` columns and extend the JSON metadata."""
        write_block_csv(model, self._dir / "block_model.csv")
        meta_path = self._dir / "block_model.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        base = "xc,yc,zc,dx,dy,dz,lith,weath,lith_code,weath_code,domain_code"
        meta["columns"] = ",".join([base, *model.extra])
        meta["estimate_columns"] = ESTIMATE_COLUMNS
        meta["class_legend"] = CLASS_LEGEND
        meta.update(notes or {})
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")


def _floats(values: Array) -> list[float | None]:
    return [float(v) if np.isfinite(v) else None for v in values]


def _experimental(e: object) -> dict[str, object]:
    lags, gamma, pairs = (getattr(e, k) for k in ("lags", "gamma", "pairs"))
    return {
        "direction": getattr(e, "direction"),  # noqa: B009
        "lags_m": _floats(lags),
        "gamma_standardised": _floats(gamma),
        "pairs": [int(v) for v in pairs],
    }


class FileVariogramStore:
    """One JSON and one PNG per domain and element, ``variogram_models.csv`` and the exports.

    ``variogram_models.csv`` lists every structure in its principal form: ranges ordered major
    >= semi-major >= minor with the direction of each axis (spec 005 AC94); the orientation of
    the fitting frame follows in the ``frame_*`` columns. ``variogram_export.csv`` and ``.md``
    hold the one-rotation form for a package (``variogram_export``).
    """

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation/variograms``)."""
        self._dir = directory

    def save(self, fits: dict[tuple[str, str], FittedVariogram]) -> None:
        """Write models, evidence, acceptance, plots and the summary table."""
        self._dir.mkdir(parents=True, exist_ok=True)
        rows = []
        for (domain, element), fit in sorted(fits.items()):
            m = fit.model
            data = m.to_dict()
            data["borrowed_from"] = fit.borrowed_from
            data["nugget_source"] = fit.nugget_source
            data["thin_domain"] = fit.thin
            data["unfolded"] = fit.frame is not None
            data["experimental"] = [_experimental(e) for e in fit.experimental]
            data["directions"] = [[float(v) for v in d] for d in fit.directions]
            data["fit_window"] = [[bool(v) for v in w] for w in fit.fit_window]
            data["downhole"] = _experimental(fit.downhole) if fit.downhole is not None else None
            data["fans"] = [
                {"plane": f.plane, "angles_deg": _floats(f.angles_deg), "score": _floats(f.score),
                 "chosen_deg": f.chosen_deg}
                for f in fit.fans
            ]  # fmt: skip
            (self._dir / f"variogram_{domain}_{element}.json").write_text(
                json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            if fit.borrowed_from is None and fit.experimental:
                plot_variograms(fit, self._dir / f"variogram_{domain}_{element}.png")
            a = fit.assessment
            verdict = "" if a is None else ("pass" if a.passed else "FAIL")
            if fit.borrowed_from and verdict:
                # the borrower's own data were never tested against the model
                verdict = f"{verdict} on {fit.borrowed_from} (borrowed)"
            worst = "" if a is None else f"{max(v for v in a.misfit if v == v):.3f}"
            principal = principal_columns(fit)
            for i, (st, cols) in enumerate(zip(m.structures, principal, strict=True), 1):
                rows.append(
                    [domain, element, fit.borrowed_from or "", fit.n_samples,
                     f"{fit.sample_variance:.5f}", f"{m.nugget:.5f}",
                     f"{m.nugget / fit.sample_variance:.3f}" if fit.sample_variance else "",
                     fit.nugget_source, i, st.kind, f"{st.sill:.5f}", *cols,
                     f"{m.azimuth_deg:g}", f"{m.plunge_deg:g}", f"{m.rotation_deg:g}",
                     "/".join(f"{r:.0f}" for r in st.ranges),
                     "yes" if fit.frame is not None else "no", verdict, worst]
                )  # fmt: skip
        with (self._dir / "variogram_models.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                ["domain", "element", "borrowed_from", "n_samples", "sample_variance", "nugget",
                 "nugget_standardised", "nugget_source", "structure", "kind", "sill",
                 *PRINCIPAL_HEADER, "frame_azimuth_deg", "frame_plunge_deg",
                 "frame_rotation_deg", "frame_ranges_m", "unfolded", "acceptance",
                 "worst_misfit"]
            )  # fmt: skip
            w.writerows(rows)
        write_exports(self._dir, fits)


class CsvDuplicateSource:
    """Field duplicates of ``qc.csv`` joined to their parent interval.

    The parent is a row of ``assay.csv`` (one row per sample) or, in the normalised store,
    its ``sample`` row with the original ``result`` of each element.
    """

    def __init__(self, raw_dir: Path) -> None:
        """Read ``qc.csv`` and the assay tables below ``raw_dir``."""
        self._dir = raw_dir

    def _parents(self) -> dict[str, dict[str, str]]:
        if (self._dir / "assay.csv").exists():
            with (self._dir / "assay.csv").open(encoding="utf-8", newline="") as fh:
                return {r["sample_id"]: r for r in csv.DictReader(fh)}
        with (self._dir / "sample.csv").open(encoding="utf-8", newline="") as fh:
            parents = {r["sample_id"]: dict(r) for r in csv.DictReader(fh)}
        columns = {"cu": "cu_pct", "au": "au_ppm"}
        with (self._dir / "result.csv").open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["result_type"] == "original" and r["sample_id"] in parents:
                    parents[r["sample_id"]].setdefault(columns[r["element"]], r["value"])
        return parents

    def load(self) -> DuplicatePairs:
        """Every field duplicate with its parent; non-numeric grades become ``nan``."""
        parents = self._parents()
        holes: list[str] = []
        depth: list[float] = []
        original: dict[str, list[float]] = {"cu": [], "au": []}
        duplicate: dict[str, list[float]] = {"cu": [], "au": []}
        with (self._dir / "qc.csv").open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                parent = parents.get(row.get("parent_sample_id") or "")
                if row.get("qc_type") != "duplicate" or parent is None:
                    continue
                holes.append(parent["hole_id"])
                depth.append(0.5 * (float(parent["from_m"]) + float(parent["to_m"])))
                for key, column in (("cu", "cu_pct"), ("au", "au_ppm")):
                    original[key].append(_number(parent.get(column)))
                    duplicate[key].append(_number(row.get(column)))
        return DuplicatePairs(
            tuple(holes),
            np.array(depth, dtype=float),
            {k: np.array(v, dtype=float) for k, v in original.items()},
            {k: np.array(v, dtype=float) for k, v in duplicate.items()},
        )


def _number(text: str | None) -> float:
    try:
        return float(text) if text not in (None, "") else float("nan")
    except ValueError:
        return float("nan")


class NpzTruthSource:
    """The true grade field written by ``pgm synth`` (``true_field.npz``), looked up by cell."""

    def __init__(self, path: Path) -> None:
        """Load the regular grid of the truth."""
        with np.load(path) as z:
            self._x, self._y, self._z = z["x"], z["y"], z["z"]
            self._cu, self._au = z["cu_pct"], z["au_ppm"]

    def at(self, xyz: Array) -> tuple[Array, Array, float]:
        """Values of the cell containing each point (``nan`` outside or above topography)."""
        out_cu = np.full(len(xyz), np.nan)
        out_au = np.full(len(xyz), np.nan)
        idx = []
        offset = np.zeros(len(xyz))
        inside = np.ones(len(xyz), dtype=bool)
        for axis, grid in enumerate((self._x, self._y, self._z)):
            step = float(grid[1] - grid[0])
            i = np.rint((xyz[:, axis] - grid[0]) / step).astype(int)
            inside &= (
                (i >= 0)
                & (i < len(grid))
                & (np.abs(xyz[:, axis] - grid[np.clip(i, 0, len(grid) - 1)]) <= step / 2 + 1e-9)
            )
            i = np.clip(i, 0, len(grid) - 1)
            offset = np.maximum(offset, np.abs(xyz[:, axis] - grid[i]))
            idx.append(i)
        out_cu[inside] = self._cu[idx[0][inside], idx[1][inside], idx[2][inside]]
        out_au[inside] = self._au[idx[0][inside], idx[1][inside], idx[2][inside]]
        return out_cu, out_au, float(offset[inside].max()) if inside.any() else float("nan")
