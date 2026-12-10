"""An A3 landscape map sheet: framed map, title block, inset, legend, graticule, scale bar."""

import math
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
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
from matplotlib_scalebar.scalebar import ScaleBar

from porphyry_geomodel.application.gis_ports import GeographicConverter
from porphyry_geomodel.domain.geodesy import to_dms

A3_MM = (420.0, 297.0)
DISCLAIMER = "SYNTHETIC DATA — FICTIONAL LOCATION"
MAP_RECT = (0.035, 0.150, 0.620, 0.800)  # left, bottom, width, height (figure fractions)
NICE_SCALES = (1000, 2000, 2500, 5000, 7500, 10000, 15000, 20000, 25000, 50000, 100000)
GRATICULE_STEPS_ARCSEC = (5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600)


@dataclass(frozen=True)
class SheetInfo:
    """Text of the title block."""

    title: str
    subtitle: str
    sheet: str
    project: str
    crs_note: str
    drawn_on: date


@dataclass(frozen=True)
class OrientationNote:
    """Angles of the north diagram and the topography source note (all degrees, east positive)."""

    declination_deg: float
    convergence_deg: float
    mine_rotation_deg: float
    date: str
    model: str
    topography: str


def fit_extent(
    bounds: tuple[float, float, float, float], margin: float = 0.08
) -> tuple[tuple[float, float], tuple[float, float], int]:
    """Map limits with the aspect of the map frame and a nice scale denominator.

    Returns ``(xlim, ylim, scale_denominator)``; the frame is 268.8 x 237.6 mm on A3.
    """
    xmin, ymin, xmax, ymax = bounds
    frame_w_m = MAP_RECT[2] * A3_MM[0] / 1000.0
    frame_h_m = MAP_RECT[3] * A3_MM[1] / 1000.0
    need = max(
        (xmax - xmin) * (1 + 2 * margin) / frame_w_m, (ymax - ymin) * (1 + 2 * margin) / frame_h_m
    )
    scale = next((s for s in NICE_SCALES if s >= need), int(math.ceil(need / 1000) * 1000))
    cx, cy = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
    half_w, half_h = scale * frame_w_m / 2, scale * frame_h_m / 2
    return (cx - half_w, cx + half_w), (cy - half_h, cy + half_h), scale


class A3Sheet:
    """Builds the sheet furniture; the caller draws the map content on ``self.ax``."""

    def __init__(self, info: SheetInfo, conv: GeographicConverter) -> None:
        """Create the figure (Agg) with its frame, title block and map axes."""
        self.info, self.conv = info, conv
        self.fig: Figure = plt.figure(figsize=(A3_MM[0] / 25.4, A3_MM[1] / 25.4))
        self.fig.add_artist(
            Rectangle(
                (0.008, 0.012), 0.984, 0.976, fill=False, lw=1.4, transform=self.fig.transFigure
            )
        )
        self.ax: Axes = self.fig.add_axes(MAP_RECT)
        self.scale = 0

    # ------------------------------------------------------------------ map frame
    def set_extent(self, bounds: tuple[float, float, float, float], margin: float = 0.08) -> int:
        """Fix the limits and return the scale denominator."""
        xlim, ylim, self.scale = fit_extent(bounds, margin)
        self.ax.set_xlim(xlim)
        self.ax.set_ylim(ylim)
        self.ax.set_aspect("equal", adjustable="box")
        return self.scale

    def finish_map(self, *, mine_grid_rotation_deg: float | None = None) -> None:
        """Ticks, graticule, scale bar, north arrow and the disclaimer box."""
        ax = self.ax
        ax.tick_params(labelsize=7, direction="in", top=False, right=False)
        ax.ticklabel_format(useOffset=False, style="plain")
        ax.set_xlabel("Easting (m), SRGI2013 / UTM zone 50S", fontsize=7)
        ax.set_ylabel("Northing (m)", fontsize=7)
        for label in ax.get_yticklabels():
            label.set_rotation(90)
            label.set_va("center")
        self._graticule()
        ax.add_artist(
            ScaleBar(
                1.0,
                "m",
                length_fraction=0.22,
                location="lower left",
                box_alpha=0.85,
                font_properties={"size": 8},
                frameon=True,
            )
        )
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
            ax.plot(e, n, color="#7a7a7a", lw=0.5, ls=(0, (4, 3)), zorder=1)
            i = int(np.argmin(np.abs(n - y1)))
            if x0 < e[i] < x1:
                ax.text(
                    e[i],
                    y1,
                    to_dms(float(lo), is_latitude=False, decimals=decimals),
                    fontsize=6,
                    ha="center",
                    va="bottom",
                    color="#444444",
                    clip_on=False,
                )
        for la in lat_lines:
            e, n = conv.geographic_to_utm(lon_span, np.full_like(lon_span, la))
            ax.plot(e, n, color="#7a7a7a", lw=0.5, ls=(0, (4, 3)), zorder=1)
            i = int(np.argmin(np.abs(e - x1)))
            if y0 < n[i] < y1:
                ax.text(
                    x1,
                    n[i],
                    to_dms(float(la), is_latitude=True, decimals=decimals),
                    fontsize=6,
                    ha="left",
                    va="center",
                    color="#444444",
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
            borderpad=0.8,
            labelspacing=0.7,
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
            family="monospace",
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
        """Bottom strip: title, sheet, scale, CRS, date, disclaimer."""
        f, info = self.fig, self.info
        y0, h = 0.022, 0.100
        cells = [
            (0.020, 0.405, "TITLE"),
            (0.425, 0.080, "SHEET"),
            (0.505, 0.095, "SCALE (A3)"),
            (0.600, 0.250, "COORDINATE SYSTEM"),
            (0.850, 0.130, "DATE"),
        ]
        f.add_artist(Rectangle((0.020, y0), 0.960, h, fill=False, lw=1.2, transform=f.transFigure))
        for x, w, label in cells:
            f.add_artist(Rectangle((x, y0), w, h, fill=False, lw=0.8, transform=f.transFigure))
            f.text(x + 0.004, y0 + h - 0.010, label, fontsize=6, color="#555555", va="top")
        f.text(0.024, y0 + h - 0.026, info.title, fontsize=15, fontweight="bold", va="top")
        f.text(0.024, y0 + h - 0.052, info.subtitle, fontsize=9, va="top")
        f.text(0.024, y0 + 0.024, info.project, fontsize=8, va="bottom")
        f.text(0.429, y0 + h - 0.040, info.sheet, fontsize=12, fontweight="bold", va="top")
        f.text(0.509, y0 + h - 0.040, f"1:{self.scale:,}", fontsize=12, fontweight="bold", va="top")
        f.text(0.604, y0 + h - 0.026, info.crs_note, fontsize=6.8, va="top", linespacing=1.4)
        f.text(0.854, y0 + h - 0.040, info.drawn_on.isoformat(), fontsize=11, va="top")
        f.text(
            0.222,
            y0 + 0.004,
            DISCLAIMER,
            fontsize=9,
            fontweight="bold",
            color="#b00020",
            ha="center",
            va="bottom",
        )

    # ------------------------------------------------------------------ output
    def save(
        self, pdf: Path, png: Path, dpi: int, small_png: Path | None = None, small_dpi: int = 50
    ) -> None:
        """Write the vector PDF, the PNG and optionally a small PNG copy."""
        pdf.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(pdf)
        self.fig.savefig(png, dpi=dpi)
        if small_png is not None:
            small_png.parent.mkdir(parents=True, exist_ok=True)
            self.fig.savefig(small_png, dpi=small_dpi)
        plt.close(self.fig)
