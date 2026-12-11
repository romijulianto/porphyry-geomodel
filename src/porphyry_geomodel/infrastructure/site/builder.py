"""Static site builder: landing page, web map, 3D viewer and technical report (Jinja2).

The site reads what the pipeline wrote (figures, GeoPackage layers, glTF scene, reports) and
copies or converts it below one directory that GitHub Pages can serve. Every page carries the
"synthetic data, fictional location" banner from the base template.
"""

import json
import re
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import geopandas as gpd
import pyogrio
from jinja2 import Environment, PackageLoader, select_autoescape

from porphyry_geomodel.infrastructure.formatting import significant
from porphyry_geomodel.infrastructure.site import markdown
from porphyry_geomodel.infrastructure.site.facts import SiteFacts, collect_facts

#: The configuration whose run the README and the methodology quote (spec 004 AC76).
QUOTED_RUN = "configs/default.yaml"


def stamp_run(page: str, run: str) -> str:
    """A standalone page copied into the site, with the run note right after ``<body>``."""
    note = f'<p class="run-note" style="font:13px sans-serif;margin:6px">{run_note(run)}</p>'
    head, sep, tail = page.partition("<body>")
    return f"{head}{sep}\n{note}{tail}" if sep else f"{note}\n{page}"


def run_note(run: str) -> str:
    """Say which run built the site, and whether the method text quotes the same run."""
    run = run.replace("\\", "/")
    if run == QUOTED_RUN or run.endswith("/" + QUOTED_RUN):
        return (
            f"Every number on this site (home page, figures, appendices and the method text) "
            f"comes from one run of <code>{QUOTED_RUN}</code>, the run quoted in the README."
        )
    return (
        f"This site was built from <code>{run}</code>. The method text quotes the run of "
        f"<code>{QUOTED_RUN}</code>, so its numbers differ from the home page, the figures and "
        "the appendices, which all come from this build."
    )


NAV = (
    ("home", "Overview", "index.html"),
    ("map", "Web map", "map.html"),
    ("viewer", "3D viewer", "viewer.html"),
    ("report", "Technical report", "report.html"),
)

#: Figures of the gallery and the report: ``docs/figures`` file name and caption.
FIGURES = (
    ("geology_model.png", "3D geological model: diorite porphyry stock, dyke and topography"),
    ("cutaway_section.png", "Block model cutaway coloured by lithology"),
    ("weathering_profile.png", "Weathering profile: leached cap, oxide, supergene and hypogene"),
    ("drillholes_cu.png", "Drillhole traces coloured by Cu"),
    ("01_permit_a3.png", "Map 1: fictional permit, location and vertex table (A3 layout)"),
    ("02_drill_plan_a3.png", "Map 2: drill plan with collars and traces (A3 layout)"),
    ("03_prospectivity_targets_a3.png", "Map 3: fuzzy prospectivity and ranked drill targets"),
    ("est_variogram_POR_HYP_cu.png", "Directional variograms and fitted model, stock Cu"),
    ("est_kna.png", "Kriging neighbourhood analysis: parent block size and search"),
    ("est_contact_profile.png", "Grade against distance to the stock contact"),
    ("est_halo_profile.png", "Halo grade against distance to the stock: proximal halo"),
    ("est_swath_all_cu.png", "Swath plot: kriged, nearest-neighbour and composite Cu"),
    ("est_truth_scatter.png", "Estimated against true Cu at block centres"),
    ("est_visual_check_section.png", "Visual check: composites over kriged blocks"),
    ("est_grade_tonnage_nsr.png", "Grade-tonnage curve by NSR: the basis of the statement"),
    ("est_grade_tonnage_curve.png", "Grade-tonnage curve by Cu cut-off (unconstrained)"),
    ("est_grade_tonnage_vs_ofr.png", "Tonnage and grade against USGS porphyry deposits"),
)
QAQC_FIGURES = (
    ("crm_control_cu_pct.png", "CRM control chart, Cu: the biased batch is flagged"),
    ("blank_cu_pct.png", "Blank samples, Cu: contamination after high-grade samples"),
    ("duplicates.png", "Field duplicates: scatter and HARD plot"),
)
APPENDICES = (
    ("validation/validation_report.md", "A. Drillhole database validation"),
    ("curation/curation_report.md", "B. Curation query register and frozen extract"),
    ("model/model_report.md", "C. Geological model validation"),
    ("estimation/eda_report.md", "D. Estimation domains and statistics"),
    ("estimation/validation_report.md", "E. Estimate validation"),
    ("estimation/resource_report.md", "F. Illustrative resource report"),
    ("targets/targeting_report.md", "G. Exploration targeting"),
    ("crs/crs_report.md", "H. Coordinate reference systems"),
    ("interop/interop_report.md", "I. Exchange formats and self round-trip checks"),
)
#: GeoPackage layers shown on the web map, with the attributes kept for the popups.
WEB_LAYERS: dict[str, tuple[str, ...] | None] = {
    "land_forest_pl": ("zone_id", "code", "ppkh_status", "overlap_ha_permit"),
    "land_spatialplan_pl": ("zone_id", "code", "overlap_ha_permit"),
    "land_parcel_pl": ("zone_id", "holder_type", "overlap_ha_permit"),
    "land_neighbourpermit_pl": ("zone_id", "name", "overlap_ha_permit"),
    "permit_boundary_pl": None,
    "dh_collar_pt3d": ("hole_id", "hole_type", "max_depth_m", "drilled_on"),
    "dh_trace_ln3d": ("hole_id", "max_depth_m"),
    "geochem_soil_pt": ("sample_id", "cu_ppm", "au_ppb", "mo_ppm"),
    "geochem_rockchip_pt": ("sample_id", "lith_code", "alteration", "cu_ppm", "au_ppb"),
    "target_drill_pl": None,
    "geol_stock_footprint_pl": None,
    "bm_cu_contour_ln": ("level_pct", "elevation_m"),
    "ref_porphyry_deposit_pt": None,
}


@dataclass(frozen=True)
class SiteLinks:
    """Public links shown in the header and footer."""

    repo: str
    site: str
    author: str
    github: str
    linkedin: str


@dataclass(frozen=True)
class SiteSources:
    """Where the pipeline wrote what the site needs."""

    raw_dir: Path
    processed_dir: Path
    outputs_dir: Path
    gpkg: Path
    figures_dir: Path
    methodology: Path
    viewer_lite_dir: Path
    gltf_dir: Path
    run: str = QUOTED_RUN  # the configuration file of the run that wrote these outputs


def _round_coords(value: object, ndigits: int = 6) -> object:
    if isinstance(value, float):
        return round(value, ndigits)
    if isinstance(value, list):
        if value and isinstance(value[0], int | float):
            return [round(float(v), ndigits) for v in value[:2]]  # drop Z
        return [_round_coords(v, ndigits) for v in value]
    return value


def _geojson(frame: gpd.GeoDataFrame, keep: tuple[str, ...] | None) -> dict[str, object]:
    wgs = frame.to_crs(4326)
    if keep is not None:
        wgs = wgs[[c for c in keep if c in wgs.columns] + ["geometry"]]
    data = json.loads(wgs.to_json(drop_id=True))
    for feature in data["features"]:
        feature["geometry"]["coordinates"] = _round_coords(feature["geometry"]["coordinates"])
    return data  # type: ignore[no-any-return]


def _bounds(layers: dict[str, dict[str, object]], name: str) -> list[list[float]] | None:
    pts: list[list[float]] = []

    def walk(c: object) -> None:
        if isinstance(c, list) and c and isinstance(c[0], float | int):
            pts.append([float(c[0]), float(c[1])])
        elif isinstance(c, list):
            for item in c:
                walk(item)

    for f in layers.get(name, {}).get("features", []):  # type: ignore[attr-defined]
        walk(f["geometry"]["coordinates"])
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [[min(xs), min(ys)], [max(xs), max(ys)]]


class SiteBuilder:
    """Build ``out_dir`` from the pipeline outputs."""

    def __init__(self, sources: SiteSources, links: SiteLinks, today: date | None = None) -> None:
        """``today`` stamps the footer (defaults to the build date)."""
        self._src = sources
        self._links = links
        self._today = (today or date.today()).isoformat()
        self._env = Environment(
            loader=PackageLoader("porphyry_geomodel.infrastructure.site", "templates"),
            autoescape=select_autoescape(["html", "j2"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self._env.filters["sig"] = significant

    def build(self, out_dir: Path) -> list[Path]:
        """Write the site; returns every file written."""
        for child in out_dir.glob("*") if out_dir.exists() else ():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        assets = out_dir / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        shutil.copy2(Path(__file__).parent / "assets" / "style.css", assets / "style.css")
        written.append(assets / "style.css")
        (out_dir / ".nojekyll").write_text("", encoding="utf-8")
        figures = self._copy_figures(assets / "figures")
        written += list(figures.values())
        facts = collect_facts(
            self._src.raw_dir, self._src.processed_dir, self._src.outputs_dir, self._src.run
        )
        scene = self._copy_scene(assets / "viewer3d")
        lite = self._copy_lite(assets / "viewer-lite")
        written += self._write_map_data(assets / "layers.js")
        written += [
            self._page(out_dir, "index", "home", self._index_ctx(facts, figures)),
            self._page(out_dir, "map", "map", {"wide": True}),
            self._page(
                out_dir,
                "viewer",
                "viewer",
                {"wide": True, "scene": scene, "lite_viewer": lite or "index.html"},
            ),
            self._page(out_dir, "report", "report", self._report_ctx(figures)),
        ]
        return written

    # -- pieces --------------------------------------------------------------------------

    def _page(self, out_dir: Path, name: str, key: str, ctx: dict[str, object]) -> Path:
        titles = {"index": "Overview", "map": "Web map", "viewer": "3D viewer", "report": "Report"}
        context: dict[str, object] = {
            "title": titles[name],
            "page": key,
            "nav": NAV,
            "links": self._links,
            "built_on": self._today,
            "run": self._src.run.replace("\\", "/"),
            "run_note": run_note(self._src.run),
            **ctx,
        }
        path = out_dir / f"{name}.html"
        path.write_text(
            self._env.get_template(f"{name}.html.j2").render(**context),
            encoding="utf-8",
            newline="\n",
        )
        return path

    def _copy_figures(self, target: Path) -> dict[str, Path]:
        target.mkdir(parents=True, exist_ok=True)
        out: dict[str, Path] = {}
        for name, _ in FIGURES:
            src = self._src.figures_dir / name
            if src.exists():
                shutil.copy2(src, target / name)
                out[name] = target / name
        for name, _ in QAQC_FIGURES:
            src = self._src.outputs_dir / "qaqc" / name
            if src.exists():
                shutil.copy2(src, target / name)
                out[name] = target / name
        return out

    def _copy_scene(self, target: Path) -> dict[str, object]:
        src = self._src.gltf_dir
        if not (src / "scene.json").exists():
            return {"layers": [], "cu_ramp": [], "cu_max_pct": 1.0}
        shutil.copytree(src, target)
        return json.loads((target / "scene.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    def _copy_lite(self, target: Path) -> str | None:
        src = self._src.viewer_lite_dir / "index.html"
        if not src.exists():
            return None
        target.mkdir(parents=True, exist_ok=True)
        page = stamp_run(src.read_text(encoding="utf-8"), str(self._src.run))
        (target / "index.html").write_text(page, encoding="utf-8", newline="\n")
        return "assets/viewer-lite/index.html"

    def _write_map_data(self, path: Path) -> list[Path]:
        if not self._src.gpkg.exists():
            return []
        present = {str(n) for n, _ in pyogrio.list_layers(self._src.gpkg)}
        layers = {
            name: _geojson(gpd.read_file(self._src.gpkg, layer=name), keep)
            for name, keep in WEB_LAYERS.items()
            if name in present
        }
        project = _bounds(layers, "permit_boundary_pl") or _bounds(layers, "dh_collar_pt3d")
        if project is None:
            return []
        centre = [(project[0][0] + project[1][0]) / 2, (project[0][1] + project[1][1]) / 2]
        view = {
            "center": centre,
            "zoom": 12,
            "bounds": project,
            "region": _bounds(layers, "ref_porphyry_deposit_pt"),
        }
        text = (
            "// Generated by pgm site from the project GeoPackage (EPSG:4326, RFC 7946).\n"
            f"window.PGM_LAYERS = {json.dumps(layers, separators=(',', ':'))};\n"
            f"window.PGM_VIEW = {json.dumps(view)};\n"
        )
        path.write_text(text, encoding="utf-8", newline="\n")
        return [path]

    def _index_ctx(self, facts: SiteFacts, figures: dict[str, Path]) -> dict[str, object]:
        gallery = [{"file": n, "caption": c} for n, c in (*FIGURES, *QAQC_FIGURES) if n in figures]
        hero = next((n for n, _ in FIGURES if n in figures), "")
        return {"facts": facts, "figures": gallery, "hero": hero}

    def _report_ctx(self, figures: dict[str, Path]) -> dict[str, object]:
        text = (
            self._src.methodology.read_text(encoding="utf-8")
            if self._src.methodology.exists()
            else ""
        )
        body = markdown.render(text, rewrite=self._rewrite)
        toc = [
            (m.group(1), re.sub(r"<[^>]+>", "", m.group(2)))
            for m in re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>', body)
        ]
        appendices = []
        for rel, title in APPENDICES:
            path = self._src.outputs_dir / rel
            if path.exists():
                html = markdown.render(path.read_text(encoding="utf-8"), heading_offset=3)
                appendices.append({"title": title, "html": html})
        gallery = [{"file": n, "caption": c} for n, c in (*QAQC_FIGURES, *FIGURES) if n in figures]
        return {"methodology": body, "toc": toc, "appendices": appendices, "figures": gallery}

    def _rewrite(self, url: str) -> str:
        """Repository-relative links of the methodology point at the source on GitHub."""
        if re.match(r"^(https?:|mailto:|#)", url):
            return url
        return f"{self._links.repo}/blob/main/{url.removeprefix('./')}"
