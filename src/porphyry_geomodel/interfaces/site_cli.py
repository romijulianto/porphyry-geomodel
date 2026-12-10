"""``pgm site``: build the static site (landing page, web map, 3D viewer, technical report)."""

import time
from pathlib import Path
from typing import Annotated

import typer

from porphyry_geomodel.infrastructure.site.builder import SiteBuilder, SiteLinks, SiteSources
from porphyry_geomodel.interfaces import geomodel_container as geo
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.settings import Settings

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="YAML configuration file.", exists=True)
]
DEFAULT_CONFIG = Path("configs/default.yaml")


def build_site(settings: Settings, run: Path = DEFAULT_CONFIG) -> SiteBuilder:
    """Wire the site builder to the folders of this configuration; ``run`` names it."""
    s = settings.site
    sources = SiteSources(
        raw_dir=settings.paths.raw_dir,
        processed_dir=settings.paths.processed_dir,
        outputs_dir=settings.paths.outputs_dir,
        gpkg=gc.gpkg_path(settings),
        figures_dir=s.figures_dir,
        methodology=s.docs_dir / "methodology.md",
        viewer_lite_dir=geo.viewer_dir(settings),
        gltf_dir=geo.figures_dir(settings) / "gltf-scene",
        run=run.as_posix(),
    )
    links = SiteLinks(s.repo_url, s.site_url, s.author, s.github_url, s.linkedin_url)
    return SiteBuilder(sources, links)


def site(
    config: ConfigOption = DEFAULT_CONFIG,
    out: Annotated[Path | None, typer.Option(help="Output directory (default: site).")] = None,
) -> None:
    """Build the static site from the pipeline outputs (run ``pgm all`` first)."""
    s = Settings.from_yaml(config)
    started = time.perf_counter()
    target = out or s.site.out_dir
    files = build_site(s, config).build(target)
    total = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    typer.echo(
        f"site: {len(files)} files written, {total / 1e6:.1f} MB in {target} "
        f"({time.perf_counter() - started:.1f} s)"
    )


def register(app: typer.Typer) -> None:
    """Attach ``pgm site`` to the main application."""
    app.command()(site)
