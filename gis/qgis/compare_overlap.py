"""Run the QGIS Processing model on every overlay and compare it with the pipeline's overlap table.

Standard library only; it calls the QGIS ``qgis_process`` launcher, so QGIS must be installed::

    python gis/qgis/compare_overlap.py                      # default GeoPackage, writes the report
    python gis/qgis/compare_overlap.py --gpkg outputs/ci-small/gis/porphyry_geomodel.gpkg

For each overlay layer it runs ``permit_overlap_ha.model3`` once (permit x overlay, hectares on the
WGS 84 ellipsoid) and compares the hectares per class code with the same classes in the pipeline's
``permit_overlap_tbl`` (shapely intersections on the UTM grid, areas from ``pyproj.Geod``). The
forest layer holds no ``APL`` polygon (the remainder is outside the forest area), so ``APL`` has no
QGIS counterpart and is listed apart. The result goes to ``gis/qgis/overlap_comparison.md``.
"""

import argparse
import csv
import os
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_QGIS = Path("C:/Program Files/QGIS 4.2.3")
MODEL = ROOT / "gis" / "qgis" / "permit_overlap_ha.model3"
#: GeoPackage layer -> category name in ``permit_overlap_tbl``
OVERLAYS = {
    "land_forest_pl": "forest_area",
    "land_spatialplan_pl": "spatial_plan",
    "land_neighbourpermit_pl": "neighbour_permit",
    "land_parcel_pl": "land_parcel",
}
ELLIPSOID = "EPSG:7030"  # WGS 84, the ellipsoid of the pipeline's geodesic area
TOLERANCE_HA = 0.01


def run_model(qgis: Path, gpkg: Path, layer: str, out_csv: Path) -> None:
    """One ``qgis_process`` run of the model for one overlay layer."""
    launcher = qgis / "bin" / "qgis_process-qgis.bat"
    source = str(gpkg).replace("\\", "/")
    command = (
        f'"{launcher}" run "{MODEL}" --ellipsoid={ELLIPSOID} '
        f'"--PERMIT={source}|layername=permit_boundary_pl" '
        f'"--OVERLAY={source}|layername={layer}" '
        f'"--overlap_table={out_csv}"'
    )
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
    if result.returncode != 0 or not out_csv.exists():
        raise RuntimeError(f"qgis_process failed for {layer}:\n{result.stdout}\n{result.stderr}")


def qgis_hectares(csv_path: Path) -> dict[str, float]:
    """``{code: hectares}`` from the model's output table."""
    with csv_path.open(newline="", encoding="utf-8") as fh:
        return {r["code"]: float(r["overlap_ha"]) for r in csv.DictReader(fh)}


def pipeline_hectares(gpkg: Path) -> dict[tuple[str, str], tuple[str, float]]:
    """``{(category, class_code): (status, hectares)}`` from ``permit_overlap_tbl``.

    The status is the pipeline's permit rule for the class (for example ``OPEN_PIT_PROHIBITED``
    for protection forest); the Processing model measures area only, so it is shown, not compared.
    """
    with sqlite3.connect(gpkg) as db:
        rows = db.execute("select category, class_code, status, overlap_ha from permit_overlap_tbl")
        return {(c, k): (s or "", float(h)) for c, k, s, h in rows}


Row = tuple[str, str, str, float, float]


def compare(gpkg: Path, qgis: Path) -> tuple[list[Row], list[str]]:
    """Rows ``(category, code, status, pipeline_ha, qgis_ha)`` and the unmatched classes."""
    pipe = pipeline_hectares(gpkg)
    rows: list[Row] = []
    seen: set[tuple[str, str]] = set()
    with tempfile.TemporaryDirectory() as tmp:
        for layer, category in OVERLAYS.items():
            out = Path(tmp) / f"{layer}.csv"
            run_model(qgis, gpkg, layer, out)
            for code, ha in sorted(qgis_hectares(out).items()):
                key = (category, code)
                status, pipe_ha = pipe.get(key, ("", float("nan")))
                rows.append((category, code, status, pipe_ha, ha))
                seen.add(key)
    missing = [f"{c}/{k}" for (c, k) in sorted(pipe) if (c, k) not in seen]
    return rows, missing


def report(gpkg: Path, rows: list[Row], missing: list[str]) -> str:
    """Markdown comparison."""
    worst = max(abs(p - q) for _, _, _, p, q in rows)
    lines = [
        "# QGIS Processing model against the pipeline: permit overlap in hectares",
        "",
        "Model `gis/qgis/permit_overlap_ha.model3`, run with `qgis_process` "
        f"(ellipsoid {ELLIPSOID}) "
        f"on `{gpkg.relative_to(ROOT).as_posix() if gpkg.is_relative_to(ROOT) else gpkg}` "
        f"on {date.today().isoformat()}. Synthetic data.",
        "",
        "| category | class | status | pipeline (ha) | QGIS (ha) | difference (ha) |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {c} | {k} | {s or '-'} | {p:.3f} | {q:.3f} | {q - p:+.4f} |" for c, k, s, p, q in rows
    ]
    lines += [
        "",
        f"Largest absolute difference: **{worst:.4f} ha** "
        f"({'within' if worst <= TOLERANCE_HA else 'OUTSIDE'} the {TOLERANCE_HA} ha tolerance).",
    ]
    if missing:
        lines.append(
            "Pipeline classes with no polygon in an overlay layer (the remainder of the permit, "
            f"not a feature): {', '.join(missing)}."
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Entry point; non-zero when a class differs by more than the tolerance."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--gpkg", type=Path, default=ROOT / "outputs/gis/porphyry_geomodel.gpkg")
    parser.add_argument("--qgis", type=Path, default=DEFAULT_QGIS)
    parser.add_argument("--out", type=Path, default=ROOT / "gis/qgis/overlap_comparison.md")
    args = parser.parse_args(argv)
    gpkg = args.gpkg.resolve()
    rows, missing = compare(gpkg, args.qgis)
    text = report(gpkg, rows, missing)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0 if max(abs(p - q) for _, _, _, p, q in rows) <= TOLERANCE_HA else 1


if __name__ == "__main__":
    sys.exit(main())
