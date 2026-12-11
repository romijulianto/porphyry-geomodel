"""Phase 4a ``pgm`` sub-commands (crs, geochem, gis, standards, target, maps, field)."""

import time
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.application.crs_report import CrsReport
from porphyry_geomodel.infrastructure.csv_repository import CuratedDataMissingError
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces import pit_container
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def _curated_report(settings: Settings) -> CrsReport:
    """The CRS report on the curated collars; a missing curated database ends the command."""
    try:
        return gc.build_crs_report(settings).execute()
    except CuratedDataMissingError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc


def crs(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Verify the CRS chain (round trip, legacy datum) and write crs_report.md."""
    s = Settings.from_yaml(config)
    report = _curated_report(s)
    op = report.operation
    typer.echo(
        f"crs: round trip max error {report.roundtrip_max_error_m * 1000:.6f} mm "
        f"over {report.n_points} collars (a consistency check, not an accuracy check)"
    )
    typer.echo(f"  legacy operation: {op.name} ({op.authority_code}), accuracy {op.accuracy_m:g} m")
    typer.echo(
        f"  legacy grid numbers read as SRGI2013 would misplace collars by {report.datum_shift_text}"
    )
    geo = gc.build_geodesy_report(s).execute()
    w = geo.wgs84
    accuracy = f"{w.accuracy_m:g} m" if w.accuracy_m is not None else "unknown"
    typer.echo(
        f"  PROJ route WGS 84 -> SRGI2013: {w.horizontal_m:.3f} m, route accuracy {accuracy} "
        f"(a routing artefact when a step is null); plate motion since the datum epoch: "
        f"{geo.epoch_drift_m:.3f} m"
    )
    typer.echo(
        f"  geoid N {geo.geoid.undulation_m:+.2f} m ({geo.geoid.model}); combined scale factor "
        f"{geo.combined_factor:.7f} ({geo.effect_per_km_m(geo.combined_factor) * 100:+.1f} cm/km)"
    )
    f = geo.fit
    scale_sd = f"{f.scale_sd * 1e6:.1f} ppm" if f.scale_sd is not None else "n/a"
    rot_sd = f"{f.rotation_sd_deg * 3600:.2f} arcsec" if f.rotation_sd_deg is not None else "n/a"
    typer.echo(
        f"  mine grid: Helmert fit of {len(f.residuals)} control points, RMS "
        f"{f.rms_m * 1000:.1f} mm, rotation {f.rotation_deg:.5f} deg +/- {rot_sd}, scale "
        f"{f.scale:.7f} +/- {scale_sd}; convergence {geo.factors.convergence_deg:+.4f} deg"
    )
    if report.roundtrip_max_error_m > s.gis.crs.roundtrip_tolerance_m:
        raise typer.Exit(code=1)


def geochem(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Generate synthetic soil, rock-chip and ground magnetic data and grid the magnetics."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    dataset = gc.build_surface_generator(s).generate()
    store = gc.build_surface_store(s)
    store.write(dataset)
    tif = gc.gis_dir(s) / "geophys_mag_tmi.tif"
    grid = gc.grid_survey_magnetics(s)
    typer.echo(
        f"geochem: {len(dataset.soil)} soil, {len(dataset.rockchip)} rock-chip samples, "
        f"{len(dataset.mag)} magnetic readings; grid {grid.nx}x{grid.ny} @ {grid.cell:g} m -> {tif} "
        f"({time.perf_counter() - started:.1f} s)"
    )


def gis(
    config: ConfigOption = DEFAULT_CONFIG,
    postgis: Annotated[
        bool, typer.Option(help="Also load PostGIS (DSN from the environment).")
    ] = False,
) -> None:
    """Publish the curated project database (GeoPackage, EPSG:9490), GeoJSON and optionally PostGIS.

    Needs the output of ``pgm curate``; the raw, defective records are never published.
    """
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    report = _curated_report(s)
    result = gc.build_publish_gis(s).execute(report)
    publisher = gc.build_publisher(s)
    if gc.block_model_exists(s):
        extra = gc.build_block_layers(s).execute()
        publisher.publish(extra)
        result.counts.update({layer.name: layer.n_features for layer in extra})
    else:
        typer.echo("  block model not found: block, contour and section layers skipped")
    shells = pit_container.build_pit_shell_layers(s).execute()
    if shells:
        publisher.publish(shells)
        result.counts.update({layer.name: layer.n_features for layer in shells})
    else:
        typer.echo("  pit shells not found (run pgm report): pit-shell layers skipped")
    exported = publisher.export_web(gc.gis_dir(s) / "web", skip=("bm_block_pt3d",))
    typer.echo(
        f"gis: {len(result.counts)} layers -> {publisher.path} ({time.perf_counter() - started:.1f} s)"
    )
    for name, n in result.counts.items():
        typer.echo(f"  {name}: {n}")
    typer.echo(f"  {len(exported)} GeoJSON files (EPSG:4326) in {gc.gis_dir(s) / 'web'}")
    if result.rejected_holes:  # cannot happen on curated data; a guard against stale tables
        typer.echo(f"  holes left out (integrity): {sorted(result.rejected_holes)}")
    if postgis:
        counts, skipped = gc.load_postgis(s)
        typer.echo(f"  PostGIS: {sum(counts.values())} rows in {len(counts)} tables")
        for name, reason in skipped.items():
            typer.echo(f"  PostGIS: layer {name} not loaded: {reason}")


def target(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Fuzzy prospectivity, ranked drill targets and ROC validation against the true footprint."""
    s = Settings.from_yaml(config)
    result = gc.build_targeting(s).execute()
    typer.echo(
        f"target: {len(result.targets)} targets; ROC AUC {result.auc:.3f} "
        f"({result.auc_without_contact:.3f} without the drilling-derived contact layer; "
        "a consistency check, not a blind test) "
        f"({result.n_footprint_cells} footprint cells of {result.n_evaluated_cells})"
    )
    v = result.validation
    cv = v.spatial_cv
    typer.echo(
        f"target: AUC {v.auc_ci.level:.0%} bootstrap interval {v.auc_ci.lower:.3f} to {v.auc_ci.upper:.3f} "
        f"(cells), {v.auc_ci_block.lower:.3f} to {v.auc_ci_block.upper:.3f} (blocks); "
        f"{v.n_positive} positive cells; soil gridded alone, "
        f"{sum(len(m.easting) for m in result.posted_geochem)} rock chips posted"
    )
    typer.echo(
        "target: layer AUC alone "
        + ", ".join(f"{k} {a:.3f}" for k, a in v.layer_auc.items())
        + f"; top 10 % of the area holds {v.capture_at(0.10):.0%} of the footprint"
    )
    typer.echo(f"target: {v.contact_verdict}")
    typer.echo(
        f"target: blocked spatial CV ({len(cv.folds)} of {cv.n_folds} folds scored): expert "
        f"{cv.mean('auc_expert'):.3f}, without contact {cv.mean('auc_expert_no_contact'):.3f}; "
        f"logistic {cv.mean('auc_logistic'):.3f}, without contact "
        f"{cv.mean('auc_logistic_no_contact'):.3f}"
    )
    for t in result.targets:
        typer.echo(
            f"  T{t.rank:02d} E {t.easting:.0f} N {t.northing:.0f}  {t.region.area_ha:.1f} ha  "
            f"score {t.region.mean_score:.2f}"
        )
    if result.auc < s.gis.targeting.min_auc:
        typer.echo(f"target: AUC below the required {s.gis.targeting.min_auc:g}")
        raise typer.Exit(code=1)


def external(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Download the checksummed public data (USGS OFR 2008-1155, Natural Earth) into data/external."""
    s = Settings.from_yaml(config)
    for name, downloaded in gc.fetch_external_data(s):
        typer.echo(
            f"external: {name} {'downloaded' if downloaded else 'cached'} (SHA-256 verified)"
        )


def maps(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Permit map, drill plan and prospectivity map as A3 PDF and PNG; permit vertex table."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    permit, files, notes = gc.render_maps(s)
    typer.echo(
        f"maps: permit {permit.permit_id}: geodesic {permit.area_geodesic_ha:.2f} ha, "
        f"planar {permit.area_planar_ha:.2f} ha ({permit.difference_pct:+.3f} %); "
        f"{len(files)} files in {gc.maps_dir(s)} ({time.perf_counter() - started:.1f} s)"
    )
    for note in notes:
        typer.echo(f"  note: {note}")


standards_app = typer.Typer(help="Data standards as code (naming, code lists, CRS, metadata).")


@standards_app.command("check")
def standards_check(
    gpkg: Annotated[
        Path | None, typer.Argument(help="GeoPackage to check (default: the project file).")
    ] = None,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """Validate a GeoPackage against the data standards; exit code 1 on any violation."""
    s = Settings.from_yaml(config)
    path = gpkg or gc.gpkg_path(s)
    if not path.exists():
        typer.echo(f"standards: {path} does not exist (run 'pgm gis' first)")
        raise typer.Exit(code=2)
    report = gc.build_standards_check().execute(path)
    report_path = path.parent / "standards_report.md"
    report_path.write_text(report.to_markdown(), encoding="utf-8", newline="\n")
    typer.echo(f"standards: {report.n_layers} layers, {len(report.violations)} violations")
    for rule, n in sorted(report.counts_by_rule().items()):
        typer.echo(f"  {rule}: {n}")
    for v in report.violations[:20]:
        typer.echo(f"  [{v.rule.value}] {v.layer}: {v.message}")
    if not report.passed:
        raise typer.Exit(code=1)


field_app = typer.Typer(help="Field data collection: template, sample dataset and import.")


@field_app.command("template")
def field_template(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Write field_mapping_template.gpkg (value lists and constraints) and a sample dataset."""
    s = Settings.from_yaml(config)
    path, n_triggers = gc.build_field_template(s)
    sample, counts = gc.write_field_sample(s)
    typer.echo(f"field: template {path} ({n_triggers} constraint triggers)")
    typer.echo(f"field: sample dataset {sample}: {sum(counts.values())} records {counts}")


@field_app.command("import")
def field_import(
    source: Annotated[
        Path | None, typer.Argument(help="Returned field GeoPackage (default: the sample).")
    ] = None,
    config: ConfigOption = DEFAULT_CONFIG,
    real: Annotated[
        bool, typer.Option("--real", help="Mark the loaded records as real (not synthetic).")
    ] = False,
) -> None:
    """Validate a returned field GeoPackage, load valid records, report the invalid ones."""
    s = Settings.from_yaml(config)
    path = source or gc.sample_path(s)
    if not path.exists():
        typer.echo(f"field: {path} does not exist (run 'pgm field template' first)")
        raise typer.Exit(code=2)
    result = gc.build_import_field(s).execute(
        path, date.today(), synthetic=not real, origin=f"field import of {path.name}"
    )
    typer.echo(
        f"field: loaded {result.n_accepted} of {sum(result.total.values())} records "
        f"into {gc.gpkg_path(s)}; rejected {len(result.rejected)} "
        f"(see {gc.field_dir(s) / 'field_import_report.md'})"
    )
    for r in result.rejected[:10]:
        typer.echo(f"  rejected {r.layer} row {r.row} {r.record_id or '(no id)'}: {r.reasons[0]}")


def register(app: typer.Typer) -> None:
    """Attach the Phase 4a commands to the main application."""
    for command in (crs, geochem, gis, target, external, maps):
        app.command()(command)
    app.add_typer(standards_app, name="standards")
    app.add_typer(field_app, name="field")


def run_chain(config: Path) -> None:
    """The Phase 4a steps of ``pgm all`` (after compositing)."""
    crs(config)
    geochem(config)
    gis(config)
    target(config)
    maps(config)
    field_template(config)
    field_import(None, config)
    standards_check(None, config)
