"""Phase 2 ``pgm`` sub-commands: curate, model, blockmodel, viz, interop."""

import shutil
import time
from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.infrastructure.interop import format_summary
from porphyry_geomodel.interfaces import geomodel_container as gc
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def curate(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Curate the validated database: logged repairs, minimal exclusions, curated CSV tables."""
    s = Settings.from_yaml(config)
    summary = gc.build_curator(s).execute()
    r = summary.result
    typer.echo(
        f"curate: {r.n_holes_in} holes in, {len(r.database.collars)} curated, "
        f"{len(r.excluded)} excluded, {len(r.actions)} actions, "
        f"{summary.residual_errors} errors left -> {gc.curated_dir(s)}"
    )
    typer.echo(
        f"  extract {r.extract.label}; queries {len(r.queries)} {r.queries_by_status()}; "
        f"low-confidence holes {sorted(r.low_confidence_holes)}"
    )
    for rule, n in sorted(r.counts_by_rule().items()):
        typer.echo(f"  {rule}: {n}")
    for e in r.excluded:
        typer.echo(f"  excluded {e.hole_id}: {e.reason}")


def model(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Build the GemPy geological model from the curated logs and validate it (AC7)."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    use_case = gc.build_geological_model(s)
    result = use_case.execute()
    v = result.validation
    typer.echo(
        f"model: {v.n_holes} holes, contacts {v.n_contacts}, lithology agreement at "
        f"{v.lithology.n} composites {100 * v.lithology.fraction:.2f} %"
        f" ({time.perf_counter() - started:.1f} s) -> {gc.model_dir(s)}"
    )
    if v.holdout is not None:
        typer.echo(
            f"  held-out {v.n_holdout_holes} holes: {100 * v.holdout.fraction:.2f} % "
            f"({v.holdout.n} composites)"
        )
    typer.echo(f"  weathering agreement {100 * v.weathering.fraction:.2f} %")
    if v.lithology_vs_truth is not None and v.weathering_vs_truth is not None:
        typer.echo(
            f"  against the true geology: lithology {100 * v.lithology_vs_truth.fraction:.2f} %, "
            f"weathering {100 * v.weathering_vs_truth.fraction:.2f} %; "
            f"logs differ from truth: {v.log_vs_truth}"
        )
    if result.fault is not None:
        f = result.fault.summary()
        detail = (
            f": dip {f['dip_deg']:.1f} toward N{f['dip_azimuth_deg']:.0f}, throw {f['throw_m']:.1f} m"
            if "dip_deg" in f
            else ""
        )
        typer.echo(f"  fault {result.fault.source}{detail}")
    m = s.modelling.model
    f1 = v.audit.get("POR_f1") if v.audit else None
    if v.audit:
        typer.echo(
            f"  accuracy vs true geometry {100 * v.audit['lithology_accuracy']:.1f} %; stock F1 "
            f"{v.audit.get('POR_f1', float('nan')):.3f}, IoU {v.audit.get('POR_iou', float('nan')):.3f}"
        )
    if m.fault is not None and m.fault.sensitivity and v.audit:
        rows = use_case.fault_sensitivity(result, m.fault.perturbation)
        gc.fault_sensitivity_writer(s).write(rows)
        for row in rows:
            typer.echo(
                f"  fault variant {row.variant}: near-fault accuracy "
                f"{100 * row.audit.get('lithology_accuracy_near_fault', float('nan')):.1f} %, "
                f"vs logs {100 * row.lithology_vs_logs:.2f} %"
            )
    failed = v.lithology.fraction < m.min_agreement
    if f1 is not None and f1 < m.min_stock_f1:
        typer.echo(f"  stock F1 {f1:.3f} is below the gate {m.min_stock_f1:.2f}")
        failed = True
    if failed:
        raise typer.Exit(code=1)


def blockmodel(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Code the parent blocks with lithology, weathering and domain; write surfaces."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    r = gc.build_block_model(s).execute()
    d = r.blocks.definition
    typer.echo(
        f"blockmodel: {d.nx} x {d.ny} x {d.nz} blocks of {d.dx:g} x {d.dy:g} x {d.dz:g} m, "
        f"{int(r.blocks.in_ground.sum())} in ground, {len(r.surfaces)} surfaces "
        f"({time.perf_counter() - started:.1f} s) -> {gc.model_dir(s)}"
    )


def viz(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Render the 3D figures (PyVista, off-screen) and the self-contained web viewer."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    files = gc.build_renderer(s).execute()
    docs = s.modelling.viz.docs_dir
    if docs:
        target = Path(docs)
        target.mkdir(parents=True, exist_ok=True)
        for f in files:
            if f.suffix == ".png":
                shutil.copy2(f, target / f.name)
    typer.echo(
        f"viz: {len(files)} files ({time.perf_counter() - started:.1f} s) -> {gc.figures_dir(s)}"
        f", viewer {gc.viewer_dir(s) / 'index.html'}"
    )


def interop(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Export CSV sets, OMF, DXF, TSurf, Surpac and block CSV; read back; derive a footprint."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    bundle = gc.assembler(s).execute()
    gc.write_mine_grid(s)  # the definition the sidecars point at (AC90)
    results = gc.build_exporter(s).execute(bundle)
    for r in results:
        typer.echo(f"  {r.format_name}: {len(r.files)} files, max error {r.max_error_m:.2e} m")
    name = s.modelling.interop.footprint_surface
    ts = gc.interop_dir(s) / "gocad-tsurf" / f"{name}.ts"
    if ts.exists():
        footprint, path = gc.build_surface_import(s).execute(ts)
        typer.echo(
            f"  imported {name}: footprint {footprint.area_m2:.0f} m2, "
            f"{len(footprint.contours)} contour levels -> {path}"
        )
    typer.echo(
        f"interop: {format_summary(r.format_name for r in results)} "
        f"({time.perf_counter() - started:.1f} s) "
        f"-> {gc.interop_dir(s)}"
    )
    if any(not r.passed for r in results):
        raise typer.Exit(code=1)


def register(app: typer.Typer) -> None:
    """Attach the Phase 2 commands to the main application."""
    app.command()(curate)
    app.command()(model)
    app.command()(blockmodel)
    app.command()(viz)
    app.command()(interop)


def run_chain(config: Path) -> None:
    """The Phase 2 steps of ``pgm all`` (after compositing)."""
    model(config)
    blockmodel(config)
    viz(config)
    interop(config)
