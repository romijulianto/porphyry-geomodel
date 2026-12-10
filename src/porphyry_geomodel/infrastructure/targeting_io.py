"""Adapters of the targeting use case: evidence source, gridder, truth footprint and writer."""

import csv
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from rasterio import features
from scipy.interpolate import griddata
from shapely.geometry import shape

from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.gis_ports import (
    EvidenceInputs,
    GeochemPoints,
    GridSpec,
)
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.application.run_targeting import TargetingResult
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.geopackage import GeoPackagePublisher
from porphyry_geomodel.infrastructure.raster import Grid, read_geotiff, write_geotiff
from porphyry_geomodel.infrastructure.surface_store import SurfaceCsvStore
from porphyry_geomodel.infrastructure.synthetic.config import DykeConfig

Array = NDArray[np.float64]


def _spec(grid: Grid, epsg: int) -> GridSpec:
    return GridSpec(grid.west, grid.north, grid.cell, grid.nx, grid.ny, epsg)


class ProjectEvidenceSource:
    """Reads the magnetic grid, surface samples, drill intercepts and the mapped dyke trend."""

    def __init__(
        self,
        mag_tif: Path,
        as_tif: Path,
        surveys: SurfaceCsvStore,
        repository: DrillholeRepository,
        transform: MineGridTransform,
        dyke: DykeConfig,
        utm_epsg: int,
        intrusion_code: str = "POR",
    ) -> None:
        """Wire the file locations and the CRS transform."""
        self._mag_tif, self._as_tif, self._surveys = mag_tif, as_tif, surveys
        self._repository, self._transform = repository, transform
        self._dyke, self._epsg, self._code = dyke, utm_epsg, intrusion_code

    def _points(self, medium: str, samples: list) -> GeochemPoints:  # type: ignore[type-arg]
        e, n = self._transform.to_utm(
            np.array([s.x for s in samples]), np.array([s.y for s in samples])
        )
        names = samples[0].values.keys()
        values = {k: np.array([s.values[k] for s in samples]) for k in names}
        return GeochemPoints(medium, e, n, values)

    def _intrusive_points(self) -> tuple[Array, Array]:
        database = self._repository.load()
        holes, _ = database.build_drillholes()
        traces = DesurveyHoles(self._repository).execute(database).traces
        xs: list[float] = []
        ys: list[float] = []
        for hole in holes:
            for lith in hole.lithologies:
                if lith.lith_code == self._code:
                    p = traces[hole.collar.hole_id].positions_at([lith.midpoint])[0]
                    xs.append(float(p[0]))
                    ys.append(float(p[1]))
        e, n = self._transform.to_utm(np.array(xs), np.array(ys))
        return e, n

    def load(self) -> EvidenceInputs:
        """Everything in UTM; the intrusion outline comes from drilling alone."""
        grid, tmi, _ = read_geotiff(self._mag_tif)
        _, analytic, _ = read_geotiff(self._as_tif)
        ie, inn = self._intrusive_points()
        d, t = self._dyke, self._transform
        de, dn = t.to_utm(t.mine_e0 + d.offset_e, t.mine_n0 + d.offset_n)
        return EvidenceInputs(
            grid=_spec(grid, self._epsg),
            tmi_nt=tmi,
            analytic_signal_nt_m=analytic,
            geochem=(
                self._points("soil", self._surveys.soil()),
                self._points("rockchip", self._surveys.rockchip()),
            ),
            intrusive_easting=ie,
            intrusive_northing=inn,
            structure=(float(de), float(dn), float(t.azimuth_to_utm(d.strike_deg))),
        )


class ScipyGridder:
    """Linear interpolation of scattered values (NaN outside the convex hull of the data)."""

    def grid(self, spec: GridSpec, easting: Array, northing: Array, values: Array) -> Array:
        """Interpolate to the cell centres of ``spec``."""
        gx, gy = spec.centres()
        return np.asarray(griddata((easting, northing), values, (gx, gy), method="linear"))


class TruthFootprint:
    """True mineralised footprint: mean true Cu in the top window of the stock above a threshold.

    Used only to validate the model; no evidence layer ever reads the truth field.
    """

    def __init__(
        self,
        truth_npz: Path,
        transform: MineGridTransform,
        apex_rl: float,
        window_m: float = 100.0,
        cu_threshold_pct: float = 0.30,
    ) -> None:
        """``window_m`` is the vertical extent below the stock apex that defines 'the stock top'."""
        self._path, self._t = truth_npz, transform
        self._apex, self._window, self._threshold = apex_rl, window_m, cu_threshold_pct

    def footprint(self, spec: GridSpec) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
        """Footprint mask and the mask of cells inside the truth grid."""
        with np.load(self._path) as truth:
            xs, ys, zs, cu = truth["x"], truth["y"], truth["z"], truth["cu_pct"]
        sel = (zs >= self._apex - self._window) & (zs <= self._apex)
        if not sel.any():
            raise ValueError("truth grid has no cells in the stock-top window")
        column = np.nanmean(np.where(np.isfinite(cu[:, :, sel]), cu[:, :, sel], np.nan), axis=2)
        gx, gy = spec.centres()
        mx, my = self._t.from_utm(gx, gy)
        step_x, step_y = xs[1] - xs[0], ys[1] - ys[0]
        ix = np.rint((mx - xs[0]) / step_x).astype(int)
        iy = np.rint((my - ys[0]) / step_y).astype(int)
        covered = (ix >= 0) & (ix < len(xs)) & (iy >= 0) & (iy < len(ys))
        values = np.full(gx.shape, np.nan)
        values[covered] = column[ix[covered], iy[covered]]
        covered &= np.isfinite(values)
        return np.where(covered, values >= self._threshold, False), covered


class TargetOutputWriter:
    """Writes GeoTIFFs, the target table and report, and publishes ``target_drill_pl``."""

    def __init__(self, gis_dir: Path, report_dir: Path, publisher: GeoPackagePublisher) -> None:
        """Rasters go to ``gis_dir``; table and report to ``report_dir``."""
        self._gis, self._report, self._publisher = gis_dir, report_dir, publisher

    def write(self, result: TargetingResult) -> None:
        """Write every product of the run."""
        spec = result.grid
        grid = Grid(spec.west, spec.north, spec.cell, spec.nx, spec.ny)
        write_geotiff(
            self._gis / "target_prospectivity.tif",
            grid,
            result.prospectivity,
            spec.epsg,
            "Fuzzy gamma prospectivity 0..1 (knowledge-driven, synthetic)",
        )
        for name, m in result.memberships.items():
            write_geotiff(
                self._gis / f"target_evidence_{name}.tif",
                grid,
                m,
                spec.epsg,
                f"Fuzzy membership {name}",
            )
        self._publisher.publish([self._layer(result)])
        self._report.mkdir(parents=True, exist_ok=True)
        with (self._report / "targets.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(
                [
                    "rank",
                    "target_id",
                    "easting",
                    "northing",
                    "area_ha",
                    "mean_score",
                    "max_score",
                    "rationale",
                ]
            )
            for t in result.targets:
                w.writerow(
                    [
                        t.rank,
                        f"T{t.rank:02d}",
                        f"{t.easting:.1f}",
                        f"{t.northing:.1f}",
                        f"{t.region.area_ha:.2f}",
                        f"{t.region.mean_score:.3f}",
                        f"{t.region.max_score:.3f}",
                        t.rationale,
                    ]
                )
        v = result.validation
        with (self._report / "success_rate.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["area_fraction", "footprint_captured", "footprint_captured_no_contact"])
            for a, c, b in zip(v.success_area, v.success_full, v.success_no_contact, strict=True):
                w.writerow([f"{a:.3f}", f"{c:.4f}", f"{b:.4f}"])
        (self._report / "targeting_report.md").write_text(
            report_markdown(result), encoding="utf-8", newline="\n"
        )

    @staticmethod
    def _layer(result: TargetingResult) -> LayerData:
        spec = result.grid
        labels = result.target_labels.astype("int32")
        polygons: dict[int, str] = {}
        for geom, value in features.shapes(
            labels,
            mask=labels > 0,
            transform=Grid(spec.west, spec.north, spec.cell, spec.nx, spec.ny).transform,
        ):
            polygons.setdefault(int(value), shape(geom).wkt)
        ranked = [t for t in result.targets if t.rank in polygons]
        return LayerData(
            name="target_drill_pl",
            geometry_type="Polygon",
            epsg=spec.epsg,
            title="Ranked drill targets from fuzzy prospectivity (synthetic)",
            columns={
                "target_id": [f"T{t.rank:02d}" for t in ranked],
                "rank": [t.rank for t in ranked],
                "score": [round(t.region.mean_score, 3) for t in ranked],
                "max_score": [round(t.region.max_score, 3) for t in ranked],
                "area_ha": [round(t.region.area_ha, 2) for t in ranked],
                "rationale": [t.rationale for t in ranked],
            },
            geometries=[polygons[t.rank] for t in ranked],
        )


#: Below this many positive cells the AUC rests on very few cells and the report says so.
FEW_POSITIVES = 30


def _posted_note(result: TargetingResult) -> str:
    posted = ", ".join(f"{len(m.easting)} {m.medium} samples" for m in result.posted_geochem)
    return (
        f"{posted or 'no other medium'}: rock chips are biased outcrop samples with a different "
        "support from a soil grid, so they are posted as points on the map and in the "
        "`geochem_rockchip_pt` layer, not gridded and not pooled with the soils)."
    )


def _auc_interval_lines(result: TargetingResult) -> list[str]:
    v = result.validation
    cell, block = v.auc_ci, v.auc_ci_block
    pct = f"{cell.level:.0%}".replace("%", " %")
    lines = [
        f"- AUC {pct} bootstrap interval (seeded, {cell.n_boot} resamples): "
        f"{cell.lower:.3f} to {cell.upper:.3f} resampling cells ({cell.n_valid} scorable), "
        f"{block.lower:.3f} to {block.upper:.3f} resampling whole {v.spatial_cv.block_m:g} m "
        f"blocks ({block.n_valid} scorable). Based on {v.n_positive} positive cells and "
        f"{cell.n_negative} negative cells.",
    ]
    if v.n_positive < FEW_POSITIVES:
        lines.append(
            f"- **Few positives.** With {v.n_positive} positive cells (a compact footprint of "
            f"{result.footprint_area_ha:.1f} ha) the AUC rests on a handful of cells in one or two "
            "squares, so it moves a lot with one cell, the cell-resampling interval is "
            "optimistic (neighbouring cells are correlated) and the folds of the spatial "
            "cross-validation hold very few positives each: read the spread of the folds as "
            "noise of that size, not as skill."
        )
    return lines


def _cv_lines(result: TargetingResult) -> list[str]:
    cv = result.validation.spatial_cv
    lines = [
        "## Blocked spatial cross-validation",
        "",
        f"Whole squares of {cv.block_m:g} m are held out ({cv.n_folds} folds, buffer of "
        f"{cv.buffer_blocks} block(s) removed from training). The expert-weight model has nothing "
        "to fit, so it is scored on the held-out blocks; a ridge logistic model is fitted on the "
        "remaining blocks, with and without the drilling-derived contact layer. "
        f"{len(cv.folds)} fold(s) scored, {cv.n_skipped} skipped (no positive cell in the test "
        "block or none left in training).",
        "",
        "| fold | test cells | footprint cells | expert | expert, no contact | logistic "
        "| logistic, no contact |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {f.fold + 1} | {f.n_test} | {f.n_positive} | {f.auc_expert:.3f} "
        f"| {f.auc_expert_no_contact:.3f} | {f.auc_logistic:.3f} | {f.auc_logistic_no_contact:.3f} |"
        for f in cv.folds
    ]
    if cv.folds:
        cols = ("auc_expert", "auc_expert_no_contact", "auc_logistic", "auc_logistic_no_contact")
        lines.append(
            "| mean (sd) | | | "
            + " | ".join(f"{cv.mean(c):.3f} ({cv.sd(c):.3f})" for c in cols)
            + " |"
        )
    return lines


def report_markdown(result: TargetingResult) -> str:
    """Targeting report: method summary, validation and the target table."""
    p, v = result.params, result.validation
    lines = [
        "# Exploration targeting report",
        "",
        "SYNTHETIC DATA - FICTIONAL LOCATION. Knowledge-driven model; weights are expert choices.",
        "",
        f"- Operator: weighted fuzzy gamma, gamma = {p.gamma:g}",
        "- Weights: " + ", ".join(f"{k} {v:g}" for k, v in p.weights.items()),
        f"- Magnetic evidence: {p.magnetic_evidence.replace('_', ' ')} "
        "(computed from the gridded total field; the field is a dipole at this magnetic "
        "latitude, so its raw maximum is displaced from the source)",
        f"- Validation: ROC AUC = {result.auc:.3f} over {result.n_evaluated_cells} cells "
        f"({result.n_footprint_cells} in the true footprint, {result.footprint_area_ha:.1f} ha)",
        *_auc_interval_lines(result),
        "- Geochemical evidence: the soil survey alone is gridded (a regular, systematic sample of "
        f"one medium; {_posted_note(result)}",
        f"- ROC AUC without the drilling-derived contact layer = {result.auc_without_contact:.3f} "
        "(surface geochemistry, magnetics and mapped structure only)",
        "- A consistency check, not a blind test: the surface data and the truth come from the "
        "same synthetic geometry, and the contact layer comes from the drilling.",
        "",
        "## Layer ablation",
        "",
        "| layer | AUC alone | AUC of the model without it |",
        "|---|---|---|",
    ]
    lines += [f"| {k} | {v.layer_auc[k]:.3f} | {v.drop_one_auc[k]:.3f} |" for k in v.layer_auc]
    lines += [
        "",
        v.contact_verdict,
        "",
        "## Success-rate curve",
        "",
        "Share of the true footprint inside the highest-scored share of the area "
        "(`success_rate.csv` has the full curve).",
        "",
        "| top share of the area | footprint captured | captured without the contact layer |",
        "|---|---|---|",
    ]
    lines += [
        f"| {a:.0%} | {v.capture_at(a):.1%} | {v.capture_at(a, without_contact=True):.1%} |"
        for a in (0.05, 0.10, 0.20, 0.30)
    ]
    lines += ["", *_cv_lines(result), ""]
    lines += [
        "## Ranked targets",
        "",
        "| rank | id | easting | northing | area (ha) | mean score | rationale |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {t.rank} | T{t.rank:02d} | {t.easting:.0f} | {t.northing:.0f} | {t.region.area_ha:.1f} "
        f"| {t.region.mean_score:.2f} | {t.rationale} |"
        for t in result.targets
    ]
    return "\n".join(lines) + "\n"
