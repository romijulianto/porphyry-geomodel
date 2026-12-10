"""Phase 4a ``pgm`` sub-commands (crs, geochem, gis, standards, target, maps, field)."""

from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def crs(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Verify the CRS chain (round trip, legacy datum) and write crs_report.md."""
    s = Settings.from_yaml(config)
    report = gc.build_crs_report(s).execute()
    op = report.operation
    typer.echo(
        f"crs: round trip max error {report.roundtrip_max_error_m * 1000:.6f} mm "
        f"over {report.n_points} collars"
    )
    typer.echo(f"  legacy operation: {op.name} ({op.authority_code}), accuracy {op.accuracy_m:g} m")
    lo, hi = report.datum_shift_range_m
    typer.echo(f"  datum shift ignored would misplace collars by {lo:.1f}-{hi:.1f} m")
    if report.roundtrip_max_error_m > s.gis.crs.roundtrip_tolerance_m:
        raise typer.Exit(code=1)


def register(app: typer.Typer) -> None:
    """Attach the Phase 4a commands to the main application."""
    app.command()(crs)


def run_chain(config: Path) -> None:
    """The Phase 4a steps of ``pgm all`` (after compositing)."""
    crs(config)
