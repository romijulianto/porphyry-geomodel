"""An A3 landscape map sheet: framed map, title block, inset, legend, grid, graticule, scale bar.

Cartographic standards (ADR-0035): the scale is one of ``STANDARD_SCALES`` and the frame is true
to that scale on A3; the sheet carries projected grid lines and a DMS graticule; text is set in
DejaVu Sans (shipped with matplotlib) and embedded in the PDF as TrueType, so the output does not
depend on a font installed on the reader's machine.
"""

import json
import math
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.ticker import FixedLocator, FormatStrFormatter

from porphyry_geomodel.application.gis_ports import GeographicConverter
from porphyry_geomodel.domain.geodesy import to_dms

A3_MM = (420.0, 297.0)
DISCLAIMER = "SYNTHETIC DATA — FICTIONAL LOCATION"
MAP_RECT = (0.035, 0.150, 0.620, 0.800)  # left, bottom, width, height (figure fractions)
#: Print scales used by the sheets: the 1-2-5 series plus 1:2,500 and 1:25,000 (ADR-0035).
STANDARD_SCALES = (1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000)
#: Spacing of the projected grid lines per scale (m): about 4 to 5 cm on paper.
GRID_INTERVAL_M = {
    1000: 50,
    2000: 100,
    2500: 100,
    5000: 250,
    10000: 500,
    20000: 1000,
    25000: 1000,
    50000: 2000,
    100000: 5000,
}
GRATICULE_STEPS_ARCSEC = (5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600)
SHEET_FONT = "DejaVu Sans"
SHEET_MONO = "DejaVu Sans Mono"
#: matplotlib settings applied to every sheet: explicit fonts, TrueType (type 42) embedding.
SHEET_RC: dict[str, object] = {
    "font.family": [SHEET_FONT],
    "font.monospace": [SHEET_MONO],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
}
#: The scale bar sits in the title block's scale cell, so its paper length is at most this (mm).
SCALE_BAR_MAX_MM = 50.0
PDF_METADATA: dict[str, str | None] = {
    "Creator": "porphyry-geomodel (matplotlib)",
    "Subject": "Synthetic data, fictional location",
    "CreationDate": None,  # no timestamp: the same inputs give the same bytes
}
UTM_NOTE = (
    "SRGI2013 / UTM zone 50S (EPSG:9490): datum SRGI2013 (ITRF2008, epoch 2012.0),\n"
    "Transverse Mercator, central meridian 117 deg E, zone 50S, grid metres."
)


@dataclass(frozen=True)
class SheetInfo:
    """Text of the title block."""

    title: str
    subtitle: str
    sheet: str
    project: str
    crs_note: str
    drawn_on: date
    data_source: str = "Synthetic data (seeded generator)."


@dataclass(frozen=True)
class OrientationNote:
    """Angles of the north diagram and the topography source note (all degrees, east positive)."""

    declination_deg: float
    convergence_deg: float
    mine_rotation_deg: float
    date: str
    model: str
    topography: str

    def write_json(self, path: Path) -> Path:
        """Write the angles beside the maps; the QGIS build script reads them from here."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return path


def fit_extent(
    bounds: tuple[float, float, float, float], margin: float = 0.08
) -> tuple[tuple[float, float], tuple[float, float], int]:
    """Map limits with the aspect of the map frame and the smallest standard scale that fits.

    Returns ``(xlim, ylim, scale_denominator)``; the frame is 260.4 x 237.6 mm on A3, so the
    limits span exactly ``scale * frame`` metres and the sheet is true to scale when printed at A3.
    A larger extent than 1:100,000 holds raises ``ValueError`` instead of taking an arbitrary scale.
    """
    xmin, ymin, xmax, ymax = bounds
    frame_w_m = MAP_RECT[2] * A3_MM[0] / 1000.0
    frame_h_m = MAP_RECT[3] * A3_MM[1] / 1000.0
    need = max(
        (xmax - xmin) * (1 + 2 * margin) / frame_w_m, (ymax - ymin) * (1 + 2 * margin) / frame_h_m
    )
    scale = next((s for s in STANDARD_SCALES if s >= need), None)
    if scale is None:
        raise ValueError(
            f"extent needs 1:{need:,.0f}; the largest standard scale is 1:{STANDARD_SCALES[-1]:,}"
        )
    cx, cy = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
    half_w, half_h = scale * frame_w_m / 2, scale * frame_h_m / 2
    return (cx - half_w, cx + half_w), (cy - half_h, cy + half_h), scale


def scale_bar_length(scale: int, max_paper_mm: float = 50.0) -> tuple[float, float]:
    """Length of the scale bar in metres (1, 2 or 5 times a power of ten) and on paper in mm.

    The longest round length that does not exceed ``max_paper_mm`` on paper at ``scale``.
    """
    limit_m = max_paper_mm / 1000.0 * scale
    power = 10.0 ** math.floor(math.log10(limit_m))
    length_m = max(m * power for m in (1.0, 2.0, 5.0, 10.0) if m * power <= limit_m + 1e-9)
    return length_m, length_m / scale * 1000.0


class A3Sheet:
    """Builds the sheet furniture; the caller draws the map content on ``self.ax``."""

    def __init__(self, info: SheetInfo, conv: GeographicConverter) -> None:
        """Create the figure (Agg) with its frame, title block and map axes."""
        self.info, self.conv = info, conv
        matplotlib.rcParams.update(SHEET_RC)
        self.fig: Figure = plt.figure(figsize=(A3_MM[0] / 25.4, A3_MM[1] / 25.4))
        self.fig.add_artist(
            Rectangle(
                (0.008, 0.012), 0.984, 0.976, fill=False, lw=1.4, transform=self.fig.transFigure
            )
        )
        self.ax: Axes = self.fig.add_axes(MAP_RECT)
        self.scale = 0
        self.scale_bar: tuple[float, float] = (0.0, 0.0)
        self.scale_axes: Axes | None = None

    # ------------------------------------------------------------------ map frame
    def set_extent(self, bounds: tuple[float, float, float, float], margin: float = 0.08) -> int:
        """Fix the limits and return the scale denominator."""
        xlim, ylim, self.scale = fit_extent(bounds, margin)
        self.scale_bar = scale_bar_length(self.scale, SCALE_BAR_MAX_MM)
        self.ax.set_xlim(xlim)
        self.ax.set_ylim(ylim)
        self.ax.set_aspect("equal", adjustable="box")
        return self.scale

    def finish_map(self, *, mine_grid_rotation_deg: float | None = None) -> None:
        """Grid, graticule, north arrow and the disclaimer box (the scale bar is in the title block)."""
        ax = self.ax
        ax.tick_params(labelsize=7, direction="in", top=False, right=False)
        ax.set_xlabel("Easting (m), SRGI2013 / UTM zone 50S", fontsize=7)
        ax.set_ylabel("Northing (m)", fontsize=7)
        self._utm_grid()
        self._graticule()
        self._north_arrow(mine_grid_rotation_deg)
        ax.text(
            0.5,
            0.985,
            DISCLAIMER,
            transform=ax.transAxes,
            ha="center",
            va="top",
            fontsize=10,
            fontweight="bold",
            color="#b00020",
            bbox={"facecolor": "white", "edgecolor": "#b00020", "boxstyle": "round,pad=0.3"},
        )
        for spine in ax.spines.values():
            spine.set_linewidth(1.2)

    def _utm_grid(self) -> None:
        """Projected grid lines at the interval of the scale, labelled in metres (bottom, left)."""
        ax = self.ax
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        step = GRID_INTERVAL_M[self.scale]
        xs = np.arange(math.ceil(x0 / step) * step, x1, step)
        ys = np.arange(math.ceil(y0 / step) * step, y1, step)
        ax.xaxis.set_major_locator(FixedLocator(xs.tolist()))
        ax.yaxis.set_major_locator(FixedLocator(ys.tolist()))
        ax.xaxis.set_major_formatter(FormatStrFormatter("%d"))
        ax.yaxis.set_major_formatter(FormatStrFormatter("%d"))
        for label in ax.get_yticklabels():
            label.set_rotation(90)
            label.set_va("center")
        for x in xs:
            (line,) = ax.plot([x, x], [y0, y1], color="#8c8c8c", lw=0.4, zorder=1.2)
            line.set_gid("utm_grid")
        for y in ys:
            (line,) = ax.plot([x0, x1], [y, y], color="#8c8c8c", lw=0.4, zorder=1.2)
            line.set_gid("utm_grid")
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)

    def _north_arrow(self, rotation_deg: float | None) -> None:
        ax = self.ax
        ax.annotate(
            "",
            xy=(0.945, 0.93),
            xytext=(0.945, 0.84),
            xycoords="axes fraction",
            arrowprops={"arrowstyle": "-|>", "lw": 2, "color": "black"},
        )
        ax.text(
            0.945, 0.945, "N", transform=ax.transAxes, ha="center", fontsize=12, fontweight="bold"
        )
        ax.text(
            0.945, 0.82, "UTM grid north", transform=ax.transAxes, ha="center", va="top", fontsize=6
        )
        if rotation_deg is not None:
            a = math.radians(rotation_deg)
            x0, y0 = 0.86, 0.84
            ax.annotate(
                "",
                xy=(x0 + 0.07 * math.sin(a) * 0.72, y0 + 0.09 * math.cos(a)),
                xytext=(x0, y0),
                xycoords="axes fraction",
                arrowprops={"arrowstyle": "-|>", "lw": 1.4, "color": "#444444", "linestyle": "--"},
            )
            ax.text(
                x0,
                0.82,
                "mine grid N",
                transform=ax.transAxes,
                ha="center",
                va="top",
                fontsize=6,
                color="#444444",
            )

    def _graticule(self) -> None:
        ax, conv = self.ax, self.conv
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        ee, nn = np.meshgrid(np.linspace(x0, x1, 8), np.linspace(y0, y1, 8))
        lon, lat = conv.utm_to_geographic(ee.ravel(), nn.ravel())
        span = max(lon.max() - lon.min(), lat.max() - lat.min()) * 3600.0
        step = (
            next((s for s in GRATICULE_STEPS_ARCSEC if span / s <= 5), GRATICULE_STEPS_ARCSEC[-1])
            / 3600.0
        )
        lon_lines = np.arange(math.floor(lon.min() / step) * step, lon.max() + step, step)
        lat_lines = np.arange(math.floor(lat.min() / step) * step, lat.max() + step, step)
        lat_span = np.linspace(lat.min() - step, lat.max() + step, 120)
        lon_span = np.linspace(lon.min() - step, lon.max() + step, 120)
        decimals = 0 if step * 3600 >= 1 else 1
        for lo in lon_lines:
            e, n = conv.geographic_to_utm(np.full_like(lat_span, lo), lat_span)
            (line,) = ax.plot(e, n, color="#1f5fa8", lw=0.6, ls=(0, (4, 3)), zorder=1.25)
            line.set_gid("graticule")
            i = int(np.argmin(np.abs(n - y1)))
            if x0 < e[i] < x1:
                ax.text(
                    e[i],
                    y1,
                    to_dms(float(lo), is_latitude=False, decimals=decimals),
                    fontsize=6,
                    ha="center",
                    va="bottom",
                    color="#1f5fa8",
                    clip_on=False,
                )
        for la in lat_lines:
            e, n = conv.geographic_to_utm(lon_span, np.full_like(lon_span, la))
            (line,) = ax.plot(e, n, color="#1f5fa8", lw=0.6, ls=(0, (4, 3)), zorder=1.25)
            line.set_gid("graticule")
            i = int(np.argmin(np.abs(e - x1)))
            if y0 < n[i] < y1:
                ax.text(
                    x1,
                    n[i],
                    to_dms(float(la), is_latitude=True, decimals=decimals),
                    fontsize=6,
                    ha="left",
                    va="center",
                    color="#1f5fa8",
                    clip_on=False,
                )
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)

    # ------------------------------------------------------------------ side panel
    def legend(
        self,
        handles: Sequence[Line2D | Rectangle],
        rect: tuple[float, float, float, float],
        title: str = "Legend",
        size: float = 8.0,
    ) -> None:
        """Legend box in the right panel."""
        ax = self.fig.add_axes(rect)
        ax.axis("off")
        leg = ax.legend(
            handles=list(handles),
            loc="upper left",
            frameon=True,
            fontsize=size,
            title=title,
            title_fontsize=size + 1,
            borderpad=0.6,
            labelspacing=0.5,
        )
        leg.get_frame().set_edgecolor("black")

    def inset(
        self, rect: tuple[float, float, float, float], draw: Callable[[Axes], None] | None
    ) -> Axes:
        """Location inset; ``draw`` fills it (``None`` leaves a note)."""
        ax = self.fig.add_axes(rect)
        if draw is None:
            ax.text(
                0.5,
                0.5,
                "Natural Earth data not downloaded\n(run: pgm external)",
                ha="center",
                va="center",
                fontsize=8,
                transform=ax.transAxes,
            )
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            draw(ax)
        ax.set_title("Location (fictional prospect)", fontsize=8, pad=3)
        for spine in ax.spines.values():
            spine.set_linewidth(1.0)
        return ax

    def text_panel(
        self, rect: tuple[float, float, float, float], text: str, size: float = 6.5
    ) -> None:
        """Monospace text block (coordinate tables)."""
        ax = self.fig.add_axes(rect)
        ax.axis("off")
        ax.text(
            0.0,
            1.0,
            text,
            family=SHEET_MONO,
            fontsize=size,
            va="top",
            ha="left",
            transform=ax.transAxes,
        )

    def orientation_diagram(
        self,
        rect: tuple[float, float, float, float],
        note: OrientationNote,
        exaggeration: float = 12,
    ) -> None:
        """Declination and grid-convergence diagram: true, grid, magnetic and mine north.

        The two small angles are drawn ``exaggeration`` times too large (stated on the diagram);
        the mine-grid rotation is drawn true to size.
        """
        ax = self.fig.add_axes(rect)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.text(0.01, 0.985, "North directions", fontsize=8, fontweight="bold", va="top")
        ox, oy, length = 0.17, 0.12, 0.62
        ratio = rect[2] * A3_MM[0] / (rect[3] * A3_MM[1])  # axes aspect: x units per y unit

        def arrow(
            angle_deg: float,
            label: str,
            style: dict[str, object],
            length_fraction: float,
            dx: float,
        ) -> None:
            a = math.radians(angle_deg)
            reach = length * length_fraction
            tip = (ox + reach * math.sin(a) / ratio, oy + reach * math.cos(a))
            ax.annotate("", xy=tip, xytext=(ox, oy), arrowprops={"arrowstyle": "-|>", **style})
            ha = "right" if dx < 0 else "left" if dx > 0 else "center"
            ax.text(tip[0] + dx, tip[1] + 0.02, label, fontsize=6.5, ha=ha, va="bottom")

        k = exaggeration
        arrow(0.0, "TN", {"lw": 1.6, "color": "black"}, 1.0, -0.012)
        arrow(note.convergence_deg * k, "GN", {"lw": 1.2, "color": "#1f5fa8"}, 0.8, -0.012)
        arrow(
            note.declination_deg * k, "MN", {"lw": 1.2, "color": "#b00020", "ls": "--"}, 0.9, 0.012
        )
        arrow(
            note.mine_rotation_deg + note.convergence_deg * k,
            "Mine N",
            {"lw": 1.2, "color": "#444444", "ls": ":"},
            0.9,
            0.0,
        )
        lines = [
            "TN true north",
            f"GN UTM grid north: convergence {note.convergence_deg:+.3f} deg",
            f"MN magnetic north: declination {note.declination_deg:+.2f} deg",
            f"   ({note.model}, {note.date}; east positive)",
            f"Mine N: {note.mine_rotation_deg:+.2f} deg from GN (true size)",
            f"Convergence and declination exaggerated x{k:g}.",
            *textwrap.wrap("Compass readings are unreliable near magnetite: use a gyro.", 50),
            *textwrap.wrap(f"Topography: {note.topography}", 50),
        ]
        ax.text(0.47, 0.90, "\n".join(lines), fontsize=6.0, va="top", linespacing=1.35)
        for spine in ax.spines.values():
            spine.set_linewidth(0.8)

    # ------------------------------------------------------------------ title block
    def title_block(self) -> None:
        """Bottom strip: title, sheet, scale and bar, CRS and grid note, data source, date."""
        f, info = self.fig, self.info
        y0, h = 0.022, 0.100
        cells = [
            (0.020, 0.290, "TITLE"),
            (0.310, 0.060, "SHEET"),
            (0.370, 0.130, "SCALE (A3)"),
            (0.500, 0.280, "COORDINATE SYSTEM AND GRIDS"),
            (0.780, 0.130, "DATA SOURCE"),
            (0.910, 0.070, "DATE"),
        ]
        f.add_artist(Rectangle((0.020, y0), 0.960, h, fill=False, lw=1.2, transform=f.transFigure))
        for x, w, label in cells:
            f.add_artist(Rectangle((x, y0), w, h, fill=False, lw=0.8, transform=f.transFigure))
            f.text(x + 0.004, y0 + h - 0.010, label, fontsize=6, color="#555555", va="top")
        f.text(0.024, y0 + h - 0.026, info.title, fontsize=13, fontweight="bold", va="top")
        f.text(0.024, y0 + h - 0.048, info.subtitle, fontsize=8, va="top")
        f.text(
            0.024, y0 + 0.020, "\n".join(textwrap.wrap(info.project, 62)), fontsize=6.5, va="bottom"
        )
        f.text(0.314, y0 + h - 0.040, info.sheet, fontsize=10, fontweight="bold", va="top")
        f.text(0.374, y0 + h - 0.034, f"1:{self.scale:,}", fontsize=12, fontweight="bold", va="top")
        self._scale_bar_axes(y0)
        grid = GRID_INTERVAL_M.get(self.scale, 0)
        notes = (
            f"{UTM_NOTE}\n{info.crs_note}\nGrid lines every {grid:,} m (grey).\n"
            "Graticule (blue, dashed): SRGI2013 (EPSG:9470), degrees, minutes, seconds."
        )
        f.text(0.504, y0 + h - 0.024, notes, fontsize=5.8, va="top", linespacing=1.35)
        f.text(
            0.784,
            y0 + h - 0.024,
            "\n".join(textwrap.wrap(info.data_source, 30)),
            fontsize=5.8,
            va="top",
            linespacing=1.35,
        )
        f.text(0.914, y0 + h - 0.040, info.drawn_on.isoformat(), fontsize=8.5, va="top")
        f.text(
            0.172,
            y0 + 0.004,
            DISCLAIMER,
            fontsize=9,
            fontweight="bold",
            color="#b00020",
            ha="center",
            va="bottom",
        )

    def _scale_bar_axes(self, y0: float) -> None:
        """Two-segment bar of a round length, drawn at A3 size in the title block's scale cell.

        The axes are ``paper_mm`` wide on the page and span ``length_m`` metres, so one millimetre
        of the bar is ``scale`` millimetres on the ground, true on a 1:1 print of the sheet.
        """
        length_m, paper_mm = self.scale_bar
        ax = self.fig.add_axes((0.376, y0 + 0.020, paper_mm / A3_MM[0], 3.0 / A3_MM[1]))
        ax.set_xlim(0.0, length_m)
        ax.set_ylim(0.0, 1.0)
        ax.axis("off")
        half = length_m / 2.0
        for i, colour in enumerate(("black", "white")):
            seg = Rectangle((i * half, 0.0), half, 1.0, facecolor=colour, edgecolor="black", lw=0.8)
            seg.set_gid("scale_bar")
            ax.add_patch(seg)
        for i in range(3):
            value = i * half
            ax.text(
                value,
                1.35,
                f"{value:,.0f}" + (" m" if i == 2 else ""),
                ha="right" if i == 2 else "center",
                va="bottom",
                fontsize=7,
            )
        ax.text(
            0.0,
            -0.6,
            f"Bar = {paper_mm:.0f} mm on A3 (1:{self.scale:,})",
            ha="left",
            va="top",
            fontsize=6.5,
        )
        self.scale_axes = ax

    # ------------------------------------------------------------------ output
    def save(
        self, pdf: Path, png: Path, dpi: int, small_png: Path | None = None, small_dpi: int = 50
    ) -> None:
        """Write the vector PDF (TrueType fonts embedded, no timestamp), the PNG and a preview."""
        pdf.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(pdf, metadata={**PDF_METADATA, "Title": f"{self.info.title} (synthetic)"})
        self.fig.savefig(png, dpi=dpi)
        if small_png is not None:
            small_png.parent.mkdir(parents=True, exist_ok=True)
            self.fig.savefig(small_png, dpi=small_dpi)
        plt.close(self.fig)
