"""Markdown report of the mine-grid deliverables: constraint layers, DTM and the grid itself."""

from collections.abc import Sequence
from pathlib import Path

from porphyry_geomodel.application.export_dtm import DtmExport
from porphyry_geomodel.application.export_mine_grid import ConstraintResult
from porphyry_geomodel.domain.constraint_layers import ConstraintLayer
from porphyry_geomodel.domain.mine_grid_definition import MineGridDefinition


def write_report(
    path: Path,
    definition: MineGridDefinition,
    layers: Sequence[ConstraintLayer],
    constraints: Sequence[ConstraintResult],
    dtm: DtmExport,
    tolerance_m: float,
) -> Path:
    """Write ``mine_grid_report.md`` and return its path."""
    t, f = definition.transform, definition.fit
    d = dtm.decimation
    lines = [
        "# Mine-grid deliverables: constraint layers, DTM and the grid definition",
        "",
        "SYNTHETIC DATA - FICTIONAL LOCATION. No file was opened in Leapfrog, Datamine, Surpac, "
        "Micromine or any other commercial package.",
        "",
        "## Mine grid",
        "",
        f"`{definition.name}`: least-squares four-parameter Helmert fit to {len(f.residuals)} "
        f"control points, scale {f.scale:.7f}, rotation {f.rotation_deg:.5f} deg, "
        f"RL = elevation + {t.rl_offset:g} m. Definition: `gis/mine_grid/mine_grid.json` "
        "(parameters, standard errors, control points, residuals), `mine_grid.wkt` (WKT2 "
        "engineering CRS) and `mine_grid.proj` (PROJ pipeline from "
        f"EPSG:{definition.utm_epsg}).",
        "",
        "## Constraint layers (AC88)",
        "",
        "Closed 3D polylines in the mine grid, Z = DTM level (RL). Layers: "
        + ", ".join(f"`{layer.name}` ({len(layer.features)})" for layer in layers)
        + f". Tolerance: {tolerance_m:g} m, read-back X, Y taken to UTM against the source, Z "
        "against the written Z.",
        "",
        "| Format | Files | Horizontal error (m) | Vertical error (m) | Read back by | Result |",
        "|---|---:|---:|---:|---|---|",
    ]
    lines += [
        f"| {r.format_name} | {len(r.files)} | {r.horizontal_error_m:.2e} | "
        f"{r.vertical_error_m:.2e} | {r.reader} | {'pass' if r.passed(tolerance_m) else 'FAIL'} |"
        for r in constraints
    ]
    lines += [
        "",
        "The GOCAD PLine and Surpac-style layouts are **unverified** against the vendor "
        "specifications (ADR-0015).",
        "",
        "## DTM (AC89)",
        "",
        f"Grid {dtm.grid.nx} x {dtm.grid.ny} nodes at {d.source_spacing_m:g} m (ASCII grid). TIN: "
        f"every {d.stride}-th node ({d.tin_spacing_m:g} m), {d.n_tin_vertices} of "
        f"{d.n_source_nodes} nodes, {d.n_triangles} triangles; against the source grid nodes the "
        f"TIN differs by at most {d.max_abs_dz_m:.2f} m (RMS {d.rms_dz_m:.2f} m).",
        "",
        "| Format | Kind | Files | Max read-back error (m) | Read back by |",
        "|---|---|---:|---:|---|",
    ]
    lines += [
        f"| {r.format_name} | {r.kind} | {len(r.files)} | {r.max_error_m:.2e} | {r.reader} |"
        for r in dtm.results
    ]
    out = path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out
