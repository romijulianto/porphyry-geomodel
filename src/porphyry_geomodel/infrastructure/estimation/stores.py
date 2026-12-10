"""File stores of the estimation step: graded block model, variogram models, true field."""

import csv
import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.estimation_models import FittedVariogram
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.infrastructure.estimation.charts import plot_variograms
from porphyry_geomodel.infrastructure.interop.block_csv import read_block_csv, write_block_csv

Array = NDArray[np.float64]

CLASS_LEGEND = "class_code: 0 Unclassified, 1 Inferred, 2 Indicated, 3 Measured (illustrative)"
ESTIMATE_COLUMNS = (
    "cu_ok (Cu %), au_ok (Au g/t): ordinary kriging at block support; cu_kvar, au_kvar: kriging "
    "variance; cu_slope, au_slope: slope of regression; n_samples, n_holes, hole_dist_m: "
    "neighbourhood support of the Cu estimate; class_code; est_domain: index of "
    "POR_HYP HALO_HYP SUPERGENE OXIDE LEACHED WASTE"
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

    def save(self, model: BlockModel) -> None:
        """Rewrite the CSV with the ``extra`` columns and extend the JSON metadata."""
        write_block_csv(model, self._dir / "block_model.csv")
        meta_path = self._dir / "block_model.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        base = "xc,yc,zc,dx,dy,dz,lith,weath,lith_code,weath_code,domain_code"
        meta["columns"] = ",".join([base, *model.extra])
        meta["estimate_columns"] = ESTIMATE_COLUMNS
        meta["class_legend"] = CLASS_LEGEND
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")


class FileVariogramStore:
    """One JSON and one PNG per domain and element, plus ``variogram_models.csv``."""

    def __init__(self, directory: Path) -> None:
        """Write below ``directory`` (``outputs/estimation/variograms``)."""
        self._dir = directory

    def save(self, fits: dict[tuple[str, str], FittedVariogram]) -> None:
        """Write models, plots and the summary table."""
        self._dir.mkdir(parents=True, exist_ok=True)
        rows = []
        for (domain, element), fit in sorted(fits.items()):
            m = fit.model
            data = m.to_dict()
            data["borrowed_from"] = fit.borrowed_from
            data["experimental"] = [
                {
                    "direction": e.direction,
                    "lags_m": [float(v) for v in e.lags],
                    "gamma": [None if not np.isfinite(v) else float(v) for v in e.gamma],
                    "pairs": [int(v) for v in e.pairs],
                }
                for e in fit.experimental
            ]
            (self._dir / f"variogram_{domain}_{element}.json").write_text(
                json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            if fit.borrowed_from is None:
                plot_variograms(fit, self._dir / f"variogram_{domain}_{element}.png")
            for i, s in enumerate(m.structures, 1):
                rows.append(
                    [domain, element, fit.borrowed_from or "", fit.n_samples,
                     f"{fit.sample_variance:.5f}", f"{m.nugget:.5f}", i, s.kind,
                     f"{s.sill:.5f}", *(f"{r:.0f}" for r in s.ranges), f"{m.azimuth_deg:g}"]
                )  # fmt: skip
        with (self._dir / "variogram_models.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                ["domain", "element", "borrowed_from", "n_samples", "sample_variance", "nugget",
                 "structure", "kind", "sill", "range_major_m", "range_semi_major_m",
                 "range_vertical_m", "azimuth_deg"]
            )  # fmt: skip
            w.writerows(rows)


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
