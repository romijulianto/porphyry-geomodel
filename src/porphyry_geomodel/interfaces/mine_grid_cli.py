"""``pgm minegrid``: constraint layers and the DTM in the mine grid, and the grid definition."""

import time
from pathlib import Path
from typing import Annotated

import numpy as np
import typer

from porphyry_geomodel.application.export_dtm import ExportDtm
from porphyry_geomodel.application.export_mine_grid import ExportConstraints
from porphyry_geomodel.domain.constraint_layers import ring_to_mine_grid
from porphyry_geomodel.infrastructure.interop.constraints import (
    CONSTRAINT_EXPORTERS,
    READERS,
    GeoPackageConstraintSource,
)
from porphyry_geomodel.infrastructure.interop.dtm_files import AsciiGridExporter, tin_exporters
from porphyry_geomodel.infrastructure.interop.mine_grid_report import write_report
from porphyry_geomodel.interfaces import geomodel_container as geo
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.georeference import build_mine_grid_definition, build_transform
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")

DTM_READERS = {
    "ascii-grid": "GDAL through rasterio (an independent reader; GDAL reads the grid as float32)",
    "dxf": READERS["dxf"].split(" (")[0] + " (audit) and GDAL/OGR (feature count)",
    "omf": READERS["omf"],
}
TERRAIN = (
    "synthetic terrain model of the generator (true ground surface plus a smooth survey error of "
    "1.2 m amplitude), RL in the mine grid; not a real DEM. Sampled on the nodes of the geological "
    "model's ground surface (the same grid where the extents overlap); the constraint layers are "
    "draped on this grid"
)


def minegrid(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Export the constraint layers and the DTM in the mine grid; publish the grid definition.

    Needs the project GeoPackage (``pgm gis`` and ``pgm target``).
    """
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    gpkg = gc.gpkg_path(s)
    if not gpkg.exists():
        typer.echo(f"minegrid: {gpkg} does not exist (run 'pgm gis' and 'pgm target' first)")
        raise typer.Exit(code=2)
    m = s.gis.mine_grid
    published = geo.write_mine_grid(s)
    definition = build_mine_grid_definition(s)
    ref = geo.mine_grid_reference(s)
    out = geo.interop_dir(s)
    transform = build_transform(s)
    source = GeoPackageConstraintSource(gpkg, m.river_buffer_codes)
    # the DTM first: the grid of the geological model's ground (same class, same lattice;
    # ADR-0028) over the constraint layers plus a margin, so the layers can be draped on it
    pts = np.vstack(
        [
            ring_to_mine_grid(f.ring_utm, transform)
            for layer in source.load()
            for f in layer.features
        ]
    )
    extent = (
        float(pts[:, 0].min() - m.dtm_margin_m),
        float(pts[:, 1].min() - m.dtm_margin_m),
        float(pts[:, 0].max() + m.dtm_margin_m),
        float(pts[:, 1].max() + m.dtm_margin_m),
    )
    dtm = ExportDtm(
        geo.terrain(s),
        m.dtm_spacing_m or s.modelling.model.dtm_spacing_m,
        m.tin_spacing_m,
        tin_exporters(),
        AsciiGridExporter(),
        out / "dtm",
        {**ref, "file": str(ref["file"])},
        DTM_READERS,
        TERRAIN,
    ).execute(extent)
    grid = dtm.grid
    constraints = ExportConstraints(
        source,
        lambda x, y: grid(np.column_stack([x, y])),  # Z: the exported DTM grid, bilinear
        transform,
        [cls() for cls in CONSTRAINT_EXPORTERS],
        out / "constraints",
        ref,
        READERS,
    )
    c_results, layers = constraints.execute()
    report = write_report(
        out / "mine_grid_report.md", definition, layers, c_results, dtm, m.tolerance_m
    )
    typer.echo(f"minegrid: definition {published[0].parent} ({len(published)} files)")
    for r in c_results:
        typer.echo(
            f"  constraints {r.format_name}: {r.n_layers} layers, {r.n_features} features, "
            f"max error {r.horizontal_error_m:.2e} m horizontal, {r.vertical_error_m:.2e} m vertical"
        )
    d = dtm.decimation
    typer.echo(
        f"  dtm: {dtm.grid.nx} x {dtm.grid.ny} nodes, TIN {d.n_triangles} triangles at "
        f"{d.tin_spacing_m:g} m (max {d.max_abs_dz_m:.2f} m, RMS {d.rms_dz_m:.2f} m from the grid)"
    )
    for r in dtm.results:
        typer.echo(f"  dtm {r.format_name}: max read-back error {r.max_error_m:.2e} m")
    typer.echo(f"minegrid: {report} ({time.perf_counter() - started:.1f} s)")
    failed = [r for r in c_results if not r.passed(m.tolerance_m)] + [
        r for r in dtm.results if r.max_error_m > (1e-3 if r.kind == "grid" else m.tolerance_m)
    ]
    if failed:
        raise typer.Exit(code=1)


def register(app: typer.Typer) -> None:
    """Attach ``pgm minegrid`` to the main application."""
    app.command()(minegrid)
