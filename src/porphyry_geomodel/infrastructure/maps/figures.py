"""The three A3 maps: permit, drill plan with geochemistry, prospectivity and targets."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyogrio
from matplotlib.axes import Axes
from matplotlib.colors import LogNorm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from numpy.typing import NDArray

from porphyry_geomodel.application.build_permit import Permit
from porphyry_geomodel.application.gis_ports import GeographicConverter
from porphyry_geomodel.infrastructure.maps.sheet import A3Sheet, OrientationNote, SheetInfo
from porphyry_geomodel.infrastructure.raster import Grid, read_geotiff

PROJECT = "Bukit Hijau porphyry Cu-Au prospect (fictional) - porphyry-geomodel, synthetic data"
CRS_NOTE = (
    "Mine grid: rotated from UTM, RL = elevation (EGM2008) + 1000 m (docs/geodesy.md).\n"
    "Fictional location."
)
DATA_SOURCE = (
    "Synthetic data from a seeded generator (porphyry-geomodel). Inset: Natural Earth; "
    "USGS OFR 2008-1155."
)
#: Abbreviation spelled out once on the sheet (ADR-0020; PP 23/2021 Pasal 1 angka 32).
PPKH_NOTE = "PPKH: Persetujuan Penggunaan Kawasan Hutan (forest-area use approval)"
RIGHT = 0.700  # left edge of the right-hand panel (figure fraction)
RIGHT_W = 0.275
DIAGRAM_RECT = (RIGHT, 0.128, RIGHT_W, 0.150)  # declination and convergence diagram, every sheet
FOREST_STYLES = (
    ("HPT", "#b5d99c", "", "Limited production forest, PPKH needed (synthetic)"),
    ("HP", "#6fb36f", "//", "Production forest, PPKH held (synthetic)"),
    ("HL", "#2e7d32", "xx", "Protection forest, open-pit mining prohibited (synthetic)"),
)
GRID_HANDLES = (
    Line2D([], [], color="#8c8c8c", lw=0.8, label="UTM grid, SRGI2013 / UTM 50S (m)"),
    Line2D([], [], color="#1f5fa8", ls="--", lw=0.9, label="Graticule SRGI2013 (DMS)"),
)
PLAN_STYLES = (
    ("MIN", "#c76a00", "Spatial plan: mining zone (synthetic)"),
    ("PLANT", "#6b8e23", "Spatial plan: plantation zone (synthetic)"),
    ("PROT", "#1f5fa8", "Spatial plan: river margin (synthetic)"),
)


@dataclass
class MapData:
    """Everything the maps draw, read from the project GeoPackage and rasters."""

    collars: gpd.GeoDataFrame
    traces: gpd.GeoDataFrame
    soil: gpd.GeoDataFrame
    rock: gpd.GeoDataFrame
    permit: gpd.GeoDataFrame
    permit_vertices: gpd.GeoDataFrame
    targets: gpd.GeoDataFrame
    prospectivity: tuple[Grid, NDArray[np.float64]] | None
    deposits: gpd.GeoDataFrame | None
    countries: gpd.GeoDataFrame | None
    prospect_lonlat: tuple[float, float]
    mine_rotation_deg: float
    forest: gpd.GeoDataFrame = field(default_factory=lambda: _empty())
    spatial_plan: gpd.GeoDataFrame = field(default_factory=lambda: _empty())
    neighbour: gpd.GeoDataFrame = field(default_factory=lambda: _empty())
    parcels: gpd.GeoDataFrame = field(default_factory=lambda: _empty())
    pit_shells: gpd.GeoDataFrame = field(default_factory=lambda: _empty())
    layers_missing: list[str] = field(default_factory=list)


def _empty() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"geometry": []}, geometry="geometry", crs=9490)


def _read(gpkg: Path, layer: str, available: set[str]) -> gpd.GeoDataFrame:
    if layer in available:
        return pyogrio.read_dataframe(gpkg, layer=layer)
    return _empty()


def load_map_data(
    gpkg: Path,
    prospectivity_tif: Path | None,
    countries_zip: Path | None,
    prospect_lonlat: tuple[float, float],
    mine_rotation_deg: float,
) -> MapData:
    """Read every layer that exists; absent ones stay empty."""
    available = {str(n) for n, _ in pyogrio.list_layers(gpkg)}
    deposits = (
        pyogrio.read_dataframe(gpkg, layer="ref_porphyry_deposit_pt")
        if "ref_porphyry_deposit_pt" in available
        else None
    )
    countries = None
    if countries_zip is not None and countries_zip.exists():
        countries = pyogrio.read_dataframe(countries_zip, bbox=(100.0, -16.0, 142.0, 12.0))
    pros = None
    if prospectivity_tif is not None and prospectivity_tif.exists():
        grid, data, _ = read_geotiff(prospectivity_tif)
        pros = (grid, data)
    return MapData(
        collars=_read(gpkg, "dh_collar_pt3d", available),
        traces=_read(gpkg, "dh_trace_ln3d", available),
        soil=_read(gpkg, "geochem_soil_pt", available),
        rock=_read(gpkg, "geochem_rockchip_pt", available),
        permit=_read(gpkg, "permit_boundary_pl", available),
        permit_vertices=_read(gpkg, "permit_vertex_pt", available),
        targets=_read(gpkg, "target_drill_pl", available),
        prospectivity=pros,
        deposits=deposits,
        countries=countries,
        prospect_lonlat=prospect_lonlat,
        mine_rotation_deg=mine_rotation_deg,
        forest=_read(gpkg, "land_forest_pl", available),
        spatial_plan=_read(gpkg, "land_spatialplan_pl", available),
        neighbour=_read(gpkg, "land_neighbourpermit_pl", available),
        parcels=_read(gpkg, "land_parcel_pl", available),
        pit_shells=_read(gpkg, "bm_pit_shell_pl", available),
    )


#: shell id -> colour, line style and legend label of its outline (spec 005 AC86)
PIT_SHELL_STYLES = (
    ("UNCONSTRAINED", "#000000", "--", "Pit shell, unconstrained (illustrative RPEEE)"),
    ("CONSTRAINED", "#d55e00", "-", "Pit shell, constrained (illustrative RPEEE)"),
)


def draw_pit_shells(ax: Axes, shells: gpd.GeoDataFrame) -> list[Line2D]:
    """Outline each pit shell of ``bm_pit_shell_pl``; returns the legend handles."""
    handles: list[Line2D] = []
    if not len(shells):
        return handles
    for shell_id, colour, style, label in PIT_SHELL_STYLES:
        sel = shells[shells["shell_id"] == shell_id]
        if len(sel):
            sel.boundary.plot(ax=ax, color=colour, linewidth=1.4, linestyle=style, zorder=4.5)
            handles.append(Line2D([], [], color=colour, ls=style, lw=1.4, label=label))
    return handles


def _location_inset(data: MapData) -> Callable[[Axes], None] | None:
    if data.countries is None:
        return None

    def draw(ax: Axes) -> None:
        assert data.countries is not None
        data.countries.plot(ax=ax, color="#e9e5dc", edgecolor="#8a8a8a", linewidth=0.4)
        if data.deposits is not None and len(data.deposits):
            data.deposits.plot(ax=ax, marker="^", color="#2e6f9e", markersize=7, zorder=3)
        lon, lat = data.prospect_lonlat
        ax.plot([lon], [lat], marker="*", color="#b00020", markersize=13, zorder=5)
        ax.annotate(
            "fictional prospect",
            (lon, lat),
            xytext=(4, -12),
            textcoords="offset points",
            fontsize=7,
            color="#b00020",
        )
        ax.set_xlabel("")
        ax.set_ylabel("")
        ax.set_xlim(106, 134)
        ax.set_ylim(-13, 8)
        ax.set_aspect("equal")
        ax.tick_params(labelsize=6)
        ax.grid(color="#bbbbbb", lw=0.3, ls=":")
        ax.text(
            0.01,
            0.01,
            "Natural Earth; USGS OFR 2008-1155 (triangles)",
            transform=ax.transAxes,
            fontsize=5.5,
            color="#555555",
        )

    return draw


def _bounds(*frames: gpd.GeoDataFrame) -> tuple[float, float, float, float]:
    boxes = [f.total_bounds for f in frames if len(f)]
    arr = np.array(boxes)
    return (
        float(arr[:, 0].min()),
        float(arr[:, 1].min()),
        float(arr[:, 2].max()),
        float(arr[:, 3].max()),
    )


class MapRenderer:
    """Renders and saves the three sheets."""

    def __init__(
        self,
        conv: GeographicConverter,
        maps_dir: Path,
        figures_dir: Path | None,
        dpi: int,
        small_dpi: int,
        drawn_on: date | None = None,
        orientation: OrientationNote | None = None,
        overlap_text: str = "",
    ) -> None:
        """Output locations and resolution; ``figures_dir=None`` skips the small copies.

        ``orientation`` adds the declination and convergence diagram to every sheet;
        ``overlap_text`` is the fixed-width overlap table printed on the permit sheet.
        """
        self._conv, self._maps, self._figs = conv, maps_dir, figures_dir
        self._dpi, self._small = dpi, small_dpi
        self._date = drawn_on or date.today()
        self._orientation, self._overlap_text = orientation, overlap_text

    def _sheet(self, title: str, subtitle: str, number: str) -> A3Sheet:
        return A3Sheet(
            SheetInfo(title, subtitle, number, PROJECT, CRS_NOTE, self._date, DATA_SOURCE),
            self._conv,
        )

    def _save(self, sheet: A3Sheet, stem: str) -> list[Path]:
        pdf, png = self._maps / f"{stem}.pdf", self._maps / f"{stem}.png"
        small = self._figs / f"{stem}.png" if self._figs is not None else None
        sheet.save(pdf, png, self._dpi, small, self._small)
        if self._figs is None:
            return [pdf, png]
        shutil.copyfile(pdf, self._figs / f"{stem}.pdf")  # the vector sheet beside its preview
        return [pdf, png, small, self._figs / f"{stem}.pdf"] if small else [pdf, png]

    def _diagram(self, sheet: A3Sheet) -> None:
        if self._orientation is not None:
            sheet.orientation_diagram(DIAGRAM_RECT, self._orientation)

    def _draw_overlays(self, ax: Axes, data: MapData) -> list[Patch | Line2D]:
        """Synthetic constraint layers under the permit; returns the legend handles."""
        handles: list[Patch | Line2D] = []
        for code, colour, hatch, label in FOREST_STYLES:
            sel = data.forest[data.forest["code"] == code] if len(data.forest) else data.forest
            if len(sel):
                sel.plot(
                    ax=ax, facecolor=colour, edgecolor="#2e5e2e", hatch=hatch, alpha=0.5, zorder=1.5
                )
                handles.append(
                    Patch(facecolor=colour, edgecolor="#2e5e2e", hatch=hatch, label=label)
                )
        for code, colour, label in PLAN_STYLES:
            sel = (
                data.spatial_plan[data.spatial_plan["code"] == code]
                if len(data.spatial_plan)
                else data.spatial_plan
            )
            if len(sel):
                sel.boundary.plot(ax=ax, color=colour, linewidth=0.9, linestyle=":", zorder=2.5)
                handles.append(Line2D([], [], color=colour, ls=":", lw=1.2, label=label))
        if len(data.parcels):
            data.parcels.plot(
                ax=ax, facecolor="#e8d3b0", edgecolor="#8a5a1c", linewidth=0.7, alpha=0.7, zorder=3
            )
            handles.append(
                Patch(
                    facecolor="#e8d3b0", edgecolor="#8a5a1c", label="Land parcel (TM-3, synthetic)"
                )
            )
        if len(data.neighbour):
            data.neighbour.boundary.plot(ax=ax, color="#6a1b9a", linewidth=1.6, zorder=3.5)
            handles.append(
                Line2D([], [], color="#6a1b9a", lw=1.6, label="Neighbouring permit (synthetic)")
            )
        return handles

    def _common_layers(self, ax: Axes, data: MapData, *, permit_style: str = "dashed") -> None:
        if len(data.permit):
            data.permit.boundary.plot(
                ax=ax,
                color="#b00020",
                linewidth=1.8,
                linestyle="--" if permit_style == "dashed" else "-",
                zorder=4,
            )

    # ------------------------------------------------------------------ (a) permit map
    def permit_map(self, data: MapData, permit: Permit) -> list[Path]:
        """Permit boundary, numbered vertices, collars and the coordinate table."""
        sheet = self._sheet("Exploration permit map", f"Permit {permit.permit_id}", "01 / 03")
        ax = sheet.ax
        sheet.set_extent(_bounds(data.permit), margin=0.02)
        overlay_handles = self._draw_overlays(ax, data)
        overlay_handles += draw_pit_shells(ax, data.pit_shells)
        data.permit.plot(ax=ax, facecolor="none", edgecolor="#b00020", linewidth=2.2, zorder=3.8)
        if len(data.collars):
            data.collars.plot(ax=ax, color="#333333", markersize=5, zorder=4)
        for v in permit.vertices:
            ax.plot(v.easting, v.northing, marker="s", color="#b00020", markersize=5, zorder=5)
            ax.annotate(
                f"{v.number:02d}",
                (v.easting, v.northing),
                xytext=(5, 5),
                textcoords="offset points",
                fontsize=8,
                fontweight="bold",
                color="#b00020",
                zorder=6,
            )
        sheet.finish_map(mine_grid_rotation_deg=data.mine_rotation_deg)
        sheet.inset((RIGHT, 0.775, RIGHT_W, 0.175), _location_inset(data))
        sheet.legend(
            [
                Patch(
                    facecolor="none",
                    edgecolor="#b00020",
                    label="Permit boundary (fictional IUP-style)",
                ),
                Line2D(
                    [],
                    [],
                    marker="s",
                    color="#b00020",
                    ls="",
                    label='Permit vertex (SRGI2013, to 1")',
                ),
                Line2D(
                    [],
                    [],
                    marker="o",
                    color="#333333",
                    ls="",
                    markersize=4,
                    label="Drillhole collar",
                ),
                *GRID_HANDLES,
                *overlay_handles,
                Line2D([], [], color="none", label=PPKH_NOTE),
            ],
            (RIGHT, 0.565, RIGHT_W, 0.205),
            # the two pit-shell entries would push a 6.5 pt legend into the coordinate table
            size=6.5 if len(overlay_handles) <= 8 else 6.0,
        )
        rows = [f"{'V':>2} {'Longitude':>13} {'Latitude':>12} {'Easting':>10} {'Northing':>10}"]
        rows += [
            f"{v.number:>2} {v.lon_dms:>13} {v.lat_dms:>12} {v.easting:>10,.0f} {v.northing:>10,.0f}"
            for v in permit.vertices
        ]
        rows += [
            "",
            f"Geodesic area: {permit.area_geodesic_ha:,.2f} ha (ellipsoid)",
            f"Planar area  : {permit.area_planar_ha:,.2f} ha (UTM grid, {permit.difference_pct:+.3f} %)",
            f"Perimeter    : {permit.perimeter_m:,.0f} m",
        ]
        sheet.text_panel(
            (RIGHT, 0.435, RIGHT_W, 0.125),
            "Coordinates (SRGI2013 DMS; UTM 50S, m)\n" + "\n".join(rows),
            size=5.8,
        )
        if self._overlap_text:
            sheet.text_panel((RIGHT, 0.285, RIGHT_W, 0.145), self._overlap_text, size=5.5)
        self._diagram(sheet)
        sheet.title_block()
        return self._save(sheet, "01_permit_a3")

    # ------------------------------------------------------------------ (b) drill plan
    def drill_plan(self, data: MapData) -> list[Path]:
        """Collars, desurveyed traces (plan view), soil Au and rock-chip samples."""
        sheet = self._sheet(
            "Drill plan and surface geochemistry",
            "Collars, traces, soil Au (ppb), rock chips",
            "02 / 03",
        )
        ax = sheet.ax
        sheet.set_extent(_bounds(data.soil, data.collars, data.traces), margin=0.05)
        mappable = None
        if len(data.soil):
            soil = data.soil.sort_values("au_ppb")
            mappable = ax.scatter(
                soil.geometry.x,
                soil.geometry.y,
                c=soil["au_ppb"],
                s=14,
                cmap="YlOrRd",
                norm=LogNorm(vmin=1, vmax=60),
                zorder=2,
                linewidths=0,
            )
        if len(data.rock):
            data.rock.plot(
                ax=ax,
                marker="^",
                color="#2e6f9e",
                markersize=14,
                zorder=3,
                edgecolor="white",
                linewidth=0.4,
            )
        if len(data.traces):
            data.traces.plot(ax=ax, color="#222222", linewidth=0.7, zorder=4)
        if len(data.collars):
            data.collars.plot(ax=ax, color="black", markersize=7, zorder=5)
        self._common_layers(ax, data)
        sheet.finish_map(mine_grid_rotation_deg=data.mine_rotation_deg)
        sheet.inset((RIGHT, 0.655, RIGHT_W, 0.295), _location_inset(data))
        sheet.legend(
            [
                Line2D(
                    [], [], marker="o", color="black", ls="", markersize=4, label="Drillhole collar"
                ),
                Line2D([], [], color="#222222", lw=1, label="Drillhole trace (plan view)"),
                Line2D(
                    [],
                    [],
                    marker="^",
                    color="#2e6f9e",
                    ls="",
                    markersize=6,
                    label="Rock-chip sample",
                ),
                Line2D(
                    [],
                    [],
                    marker="o",
                    color="#e6550d",
                    ls="",
                    markersize=4,
                    label="Soil sample (Au ppb)",
                ),
                Line2D([], [], color="#b00020", ls="--", lw=1.4, label="Permit boundary"),
                *GRID_HANDLES,
            ],
            (RIGHT, 0.470, RIGHT_W, 0.175),
        )
        if mappable is not None:
            cax = sheet.fig.add_axes((RIGHT + 0.01, 0.405, RIGHT_W - 0.03, 0.018))
            cb = sheet.fig.colorbar(mappable, cax=cax, orientation="horizontal")
            cb.set_label("Soil Au (ppb), log scale", fontsize=8)
            cb.ax.tick_params(labelsize=7)
        self._diagram(sheet)
        sheet.text_panel(
            (RIGHT, 0.290, RIGHT_W, 0.080),
            f"Holes: {len(data.collars)} curated   Soil samples: {len(data.soil)}\n"
            f"Rock chips: {len(data.rock)}\nTraces: minimum-curvature desurvey.\n"
            "Synthetic data from a seeded generator.",
            size=7.5,
        )
        sheet.title_block()
        return self._save(sheet, "02_drill_plan_a3")

    # ------------------------------------------------------------------ (c) targets
    def target_map(self, data: MapData) -> list[Path]:
        """Prospectivity raster with ranked drill targets."""
        sheet = self._sheet(
            "Prospectivity and ranked drill targets",
            "Fuzzy gamma overlay; targets validated against the synthetic truth",
            "03 / 03",
        )
        ax = sheet.ax
        if data.prospectivity is not None:
            grid, arr = data.prospectivity
            bounds = (
                grid.west,
                grid.north - grid.ny * grid.cell,
                grid.west + grid.nx * grid.cell,
                grid.north,
            )
        else:
            bounds = _bounds(data.collars)
        sheet.set_extent(bounds, margin=0.04)
        image = None
        if data.prospectivity is not None:
            grid, arr = data.prospectivity
            image = ax.imshow(
                np.ma.masked_invalid(arr),
                extent=(
                    grid.west,
                    grid.west + grid.nx * grid.cell,
                    grid.north - grid.ny * grid.cell,
                    grid.north,
                ),
                origin="upper",
                cmap="YlOrRd",
                vmin=0,
                vmax=1,
                zorder=1,
                interpolation="nearest",
            )
        if len(data.targets):
            data.targets.boundary.plot(ax=ax, color="#0b3d91", linewidth=2.2, zorder=5)
            for row in data.targets.itertuples():
                pt = row.geometry.representative_point()
                ax.annotate(
                    f"T{int(row.rank):02d}",
                    (pt.x, pt.y),
                    fontsize=11,
                    fontweight="bold",
                    color="#0b3d91",
                    ha="center",
                    zorder=6,
                    bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none", "pad": 1.5},
                )
        if len(data.collars):
            data.collars.plot(ax=ax, color="black", markersize=5, zorder=4)
        if len(data.rock):  # posted, not gridded: biased outcrop samples (AC81)
            data.rock.plot(
                ax=ax,
                marker="^",
                color="#1b7837",
                edgecolor="white",
                linewidth=0.4,
                markersize=22,
                zorder=6,
            )
        self._common_layers(ax, data)
        sheet.finish_map(mine_grid_rotation_deg=data.mine_rotation_deg)
        sheet.inset((RIGHT, 0.655, RIGHT_W, 0.295), _location_inset(data))
        sheet.legend(
            [
                Line2D(
                    [],
                    [],
                    marker="^",
                    color="#1b7837",
                    ls="",
                    markersize=6,
                    label="Rock chip (posted, not gridded)",
                ),
                Patch(
                    facecolor="none",
                    edgecolor="#0b3d91",
                    linewidth=2,
                    label="Ranked drill target (T01 = best)",
                ),
                Line2D(
                    [], [], marker="o", color="black", ls="", markersize=4, label="Drillhole collar"
                ),
                Line2D([], [], color="#b00020", ls="--", lw=1.4, label="Permit boundary"),
                *GRID_HANDLES,
            ],
            (RIGHT, 0.505, RIGHT_W, 0.14),
        )
        if image is not None:
            cax = sheet.fig.add_axes((RIGHT + 0.01, 0.465, RIGHT_W - 0.03, 0.018))
            cb = sheet.fig.colorbar(image, cax=cax, orientation="horizontal")
            cb.set_label("Prospectivity (0 low, 1 high)", fontsize=8)
            cb.ax.tick_params(labelsize=7)
        lines = ["Targets (rank, area, mean score):"]
        for row in data.targets.itertuples():
            lines.append(f"T{int(row.rank):02d}  {row.area_ha:6.1f} ha  {row.score:.2f}")
        self._diagram(sheet)
        sheet.text_panel(
            (RIGHT, 0.285, RIGHT_W, 0.150),
            "\n".join(lines)
            + "\n\nMethod: docs/targeting.md\nEvidence: Au-Mo-Cu soil index (soil\n"
            "grid alone; rock chips posted), magnetics,\ndrilled contact, dyke trend.\nWeights are expert choices.",
            size=7.5,
        )
        sheet.title_block()
        return self._save(sheet, "03_prospectivity_targets_a3")

    def render_all(self, data: MapData, permit: Permit) -> list[Path]:
        """All three sheets; returns every file written."""
        out = self.permit_map(data, permit) + self.drill_plan(data) + self.target_map(data)
        plt.close("all")
        return out
