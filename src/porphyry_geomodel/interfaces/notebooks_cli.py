"""``pgm notebooks``: execute the training notebooks and write them as static HTML (AC63)."""

from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.infrastructure.site.notebook_pages import publish_notebooks

ROOT = Path(__file__).resolve().parents[3]


def notebooks(
    out: Annotated[Path, typer.Option(help="Folder for the HTML pages.")] = Path("site/notebooks"),
    source: Annotated[Path, typer.Option(help="Folder of the .ipynb files.")] = ROOT / "notebooks",
) -> None:
    """Execute every notebook under ``notebooks/`` and publish it as an HTML page with its outputs.

    Needs the development dependencies (``nbclient``, ``ipykernel``). The notebooks are stored
    without outputs; running this is how a reader sees them executed (TD-004).
    """
    try:
        written = publish_notebooks(sorted(source.glob("0*.ipynb")), out, ROOT)
    except ModuleNotFoundError as exc:
        typer.echo(f"notebooks: {exc.name} is missing; run `uv sync` (dev group)", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"notebooks: {len(written) - 1} executed notebooks -> {out}")


def register(app: typer.Typer) -> None:
    """Add the command to the application."""
    app.command()(notebooks)
