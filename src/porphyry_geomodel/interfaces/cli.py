"""``pgm`` command line interface."""

import time
from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces import (
    container,
    estimation_cli,
    geomodel_cli,
    gis_cli,
    mine_grid_cli,
    notebooks_cli,
    site_cli,
    validation_cli,
)
from porphyry_geomodel.interfaces.settings import Settings

app = typer.Typer(
    help="Open 3D geological modelling and resource estimation for a synthetic porphyry Cu-Au deposit.",
    no_args_is_help=True,
)
ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def _settings(config: Path) -> Settings:
    return Settings.from_yaml(config)


@app.command()
def synth(
    config: ConfigOption = DEFAULT_CONFIG,
    clean: Annotated[bool, typer.Option(help="Write the defect-free variant.")] = False,
    truth: Annotated[bool, typer.Option(help="Also write the true grade field.")] = True,
) -> None:
    """Generate the synthetic drillhole database (and the true grade field)."""
    s = _settings(config)
    started = time.perf_counter()
    dataset = container.build_generator(s).generate(defects=not clean, truth=truth)
    write_dataset(dataset, s.paths.raw_dir, s.paths.truth_dir if truth else None)
    m = dataset.manifest
    typer.echo(
        f"synth: {m['n_holes']} holes, {m['n_samples']} samples, {m['n_qc_samples']} QC samples "
        f"-> {s.paths.raw_dir} ({time.perf_counter() - started:.1f} s)"
    )
    for defect, n in m["counts"].items():
        typer.echo(f"  injected {defect}: {n}")


@app.command()
def validate(
    config: ConfigOption = DEFAULT_CONFIG,
    strict: Annotated[bool, typer.Option(help="Exit with code 1 if any error is found.")] = False,
) -> None:
    """Validate the database; writes validation_report.md and issues.csv."""
    s = _settings(config)
    report = container.build_validator(s).execute()
    typer.echo(f"validate: {len(report.issues)} issues, {report.error_count} errors")
    for defect, n in sorted(report.counts_by_type().items(), key=lambda kv: kv[0].value):
        typer.echo(f"  {defect.value}: {n}")
    if strict and report.error_count:
        raise typer.Exit(code=1)


@app.command()
def qaqc(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Review CRMs, blanks and duplicates and draw the QA/QC charts."""
    s = _settings(config)
    review = container.build_qaqc_review(s).execute()
    typer.echo(f"qaqc: flagged batches {list(review.flagged_batches)}")
    typer.echo(f"  contaminated blanks {list(review.contaminated_blanks)}")
    typer.echo(f"  CRM mislabels {[m.sample_id for m in review.mislabels]}")
    typer.echo(f"  re-assay requests {len(review.reassay_requests)}")
    for d in review.duplicate_summary:
        typer.echo(
            f"  {d.duplicate_type} duplicates {d.element}: HARD p90 {d.hard_p90 * 100:.1f} % "
            f"(limit {d.limit * 100:.0f} %, {d.pass_fraction * 100:.0f} % within)"
        )
    for element, p90 in review.hard_p90.items():
        typer.echo(f"  HARD p90 {element}: {p90 * 100:.1f} %")
    if review.umpire is not None:
        for u in review.umpire.statistics:
            typer.echo(
                f"  umpire {u.element} ({review.umpire.laboratory}): {u.n_pairs} pairs, bias "
                f"{u.bias_pct:+.2f} % [{u.bias_ci_pct[0]:+.2f}, {u.bias_ci_pct[1]:+.2f}], RMA slope "
                f"{u.rma.slope:.3f}, HARD p90 {u.hard_p90 * 100:.1f} %, "
                f"{'pass' if u.passed else 'FAIL ' + ','.join(u.failures)}"
            )
    typer.echo(f"  charts in {s.paths.outputs_dir / 'qaqc'}")


@app.command()
def composite(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Desurvey, composite and cap the assays; writes composites.csv."""
    s = _settings(config)
    result = container.build_compositor(s).execute()
    typer.echo(
        f"composite: {len(result.composites)} composites of {result.composite_length_m:g} m, "
        f"{len(result.rejected)} holes skipped -> {s.paths.processed_dir}"
    )


geomodel_cli.register(app)
estimation_cli.register(app)
gis_cli.register(app)
mine_grid_cli.register(app)
site_cli.register(app)
validation_cli.register(app)
notebooks_cli.register(app)


@app.command(name="all")
def run_all(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Run every implemented step in order (later phases extend this chain)."""
    synth(config)
    validate(config)
    qaqc(config)
    geomodel_cli.curate(config)
    composite(config)
    geomodel_cli.model(config)
    geomodel_cli.blockmodel(config)
    estimation_cli.run_chain(config)
    geomodel_cli.viz(config)
    geomodel_cli.interop(config)
    gis_cli.run_chain(config)
    mine_grid_cli.minegrid(config)


if __name__ == "__main__":  # pragma: no cover
    app()
