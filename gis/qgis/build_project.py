"""Build the QGIS project, the A3 permit layout and the drill-target atlas (optional PyQGIS tool).

Run it with the Python that ships with QGIS, never with the repository's own environment (QGIS is
an external desktop tool: the repository's runtime has no dependency on it)::

    set QT_QPA_PLATFORM=offscreen
    "C:/Program Files/QGIS 4.2.3/bin/python-qgis.bat" gis/qgis/build_project.py

Prerequisite: ``uv run pgm all --config configs/default.yaml`` (it writes the GeoPackage and the
prospectivity raster under ``outputs/gis/``). The script

1. loads the layers of the pipeline's GeoPackage and the prospectivity raster, styles them
   (the QML files in ``gis/styles`` where one exists, code otherwise) and writes
   ``gis/qgis/porphyry_geomodel.qgz`` with **relative** data sources;
2. adds two print layouts, both to the cartographic standards of ADR-0032: ``permit_a3`` (A3
   landscape permit map at a standard scale: title block with scale ratio, CRS, source and date;
   legend; scale bar; SRGI2013 / UTM 50S grid beside a DMS graticule; north diagram with grid,
   true and magnetic north; permit vertex table) and ``target_atlas_a3`` (the same furniture, an
   atlas with one page per drill target, stepping through the standard scales);
3. renders both to ``gis/qgis/renders/`` (PNG previews, and a PDF of each layout).

Text is set in DejaVu Sans, registered from the matplotlib that ships inside the QGIS Python, so no
system font is assumed. The north diagram reads ``outputs/maps/orientation.json``, written by
``pgm maps`` from the convergence and the declination the pipeline already computes.

A project saved by QGIS 4 may not open in QGIS 3.x: see ``gis/qgis/README.md``.
Data are synthetic and the location is fictional (ADR-0003).
"""

import argparse
import datetime
import itertools
import json
import math
import os
import re
import sys
import zipfile
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsColorRampLegendNodeSettings,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsGradientColorRamp,
    QgsGraduatedSymbolRenderer,
    QgsLayerTreeModel,
    QgsLayoutExporter,
    QgsLayoutFrame,
    QgsLayoutItemAttributeTable,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemMapGrid,
    QgsLayoutItemPage,
    QgsLayoutItemPicture,
    QgsLayoutItemPolyline,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutMeasurement,
    QgsLayoutObject,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLayoutTableColumn,
    QgsLegendStyle,
    QgsLineSymbol,
    QgsMapLayerLegendUtils,
    QgsMapThemeCollection,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsPrintLayout,
    QgsProject,
    QgsProperty,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSingleBandPseudoColorRenderer,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QLocale, QPointF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QPolygonF

ROOT = Path(__file__).resolve().parents[2]
QGIS_DIR = ROOT / "gis" / "qgis"
STYLES = ROOT / "gis" / "styles"
PROJECT_NAME = "porphyry_geomodel.qgz"
UTM_EPSG = "EPSG:9490"  # SRGI2013 / UTM zone 50S
GEO_EPSG = "EPSG:9470"  # SRGI2013 geographic, the graticule
#: Print scales and grid spacing (m); kept in step with ``infrastructure/maps/sheet.py`` (a test
#: compares them). The 1-2-5 series plus 1:2,500 and 1:25,000 (ADR-0032).
STANDARD_SCALES = (1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000)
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
#: Spacing of the DMS graticule (arc-seconds) per scale: about the same paper spacing as the grid.
GEO_STEP_ARCSEC = {
    1000: 5,
    2000: 5,
    2500: 10,
    5000: 15,
    10000: 30,
    20000: 60,
    25000: 60,
    50000: 120,
    100000: 300,
}
FONT_FAMILY = "DejaVu Sans"
FONT_FILES = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
UTM_NOTE = (
    "SRGI2013 / UTM zone 50S (EPSG:9490): datum SRGI2013 (ITRF2008, epoch 2012.0), "
    "Transverse Mercator, central meridian 117 deg E, zone 50S, grid metres (grey lines). "
    "Graticule (blue, dashed): SRGI2013 geographic (EPSG:9470), degrees, minutes, seconds."
)
PROJECT_LINE = "Bukit Hijau porphyry Cu-Au prospect (fictional) - porphyry-geomodel, synthetic data"
SOURCE_LINE = (
    "Synthetic data, fictional location. Source: porphyry-geomodel pipeline output "
    "(outputs/gis/porphyry_geomodel.gpkg). Overlays are synthetic and illustrative."
)
MAP_W, MAP_H = 276, 228  # mm; 2,760 x 2,280 m at 1:10,000
DISCLAIMER = "SYNTHETIC DATA \u2014 FICTIONAL LOCATION"
MM = Qgis.LayoutUnit.Millimeters

# layer id in the project -> (GeoPackage layer, group). Order is top to bottom in the layer tree.
VECTORS = (
    ("target_drill_pl", "Targets"),
    ("dh_collar_pt3d", "Drilling"),
    ("dh_composite_pt3d", "Drilling"),
    ("dh_trace_ln3d", "Drilling"),
    ("geochem_rockchip_pt", "Surface geochemistry"),
    ("geochem_soil_pt", "Surface geochemistry"),
    ("geol_stock_contour_ln", "Geology"),
    ("geol_stock_footprint_pl", "Geology"),
    ("bm_pit_shell_pl", "Resource (illustrative RPEEE)"),
    ("permit_boundary_pl", "Permit and land overlays"),
    ("permit_vertex_pt", "Permit and land overlays"),
    ("land_neighbourpermit_pl", "Permit and land overlays"),
    ("land_parcel_pl", "Permit and land overlays"),
    ("land_spatialplan_pl", "Permit and land overlays"),
    ("land_forest_pl", "Permit and land overlays"),
)
RASTER = ("target_prospectivity", "target_prospectivity.tif", "Prospectivity")
#: Layers drawn in each theme (the permit sheet shows overlays, the atlas shows the evidence).
THEMES = {
    "permit_overview": {
        "permit_boundary_pl",
        "permit_vertex_pt",
        "land_neighbourpermit_pl",
        "land_parcel_pl",
        "land_spatialplan_pl",
        "land_forest_pl",
        "geol_stock_footprint_pl",
        "bm_pit_shell_pl",
        "dh_collar_pt3d",
        "target_drill_pl",
    },
    "target_atlas": {
        "target_prospectivity",
        "target_drill_pl",
        "dh_collar_pt3d",
        "dh_composite_pt3d",
        "dh_trace_ln3d",
        "geochem_rockchip_pt",
        "geol_stock_footprint_pl",
        "permit_boundary_pl",
    },
}
LEGEND_ORDER = {
    "permit_overview": (
        "target_drill_pl",
        "dh_collar_pt3d",
        "geol_stock_footprint_pl",
        "bm_pit_shell_pl",
        "permit_boundary_pl",
        "land_neighbourpermit_pl",
        "land_parcel_pl",
        "land_spatialplan_pl",
        "land_forest_pl",
    ),
    "target_atlas": (
        "target_drill_pl",
        "dh_collar_pt3d",
        "dh_composite_pt3d",
        "dh_trace_ln3d",
        "geochem_rockchip_pt",
        "geol_stock_footprint_pl",
        "permit_boundary_pl",
        "target_prospectivity",
    ),
}
#: pit shells of spec 005 AC86 (ADR-0027): the same colours and line styles as the matplotlib
#: permit sheet (``infrastructure/maps/figures.PIT_SHELL_STYLES``)
PIT_SHELLS = {
    "UNCONSTRAINED": ("Pit shell, unconstrained (illustrative RPEEE)", "#000000", "dash"),
    "CONSTRAINED": ("Pit shell, constrained (illustrative RPEEE)", "#d55e00", "solid"),
}
FOREST = {
    "HPT": ("Limited production forest (PPKH needed, not held)", "#f2c14e"),
    "HP": ("Production forest (PPKH held, synthetic case)", "#8bc34a"),
    "HL": ("Protection forest (open-pit mining prohibited)", "#2e7d32"),
}
LEGEND_LABELS = {
    "target_drill_pl": "Ranked drill target (T01 = best)",
    "dh_collar_pt3d": "Drillhole collar",
    "dh_composite_pt3d": "Drill composites by Cu (%), doubling classes",
    "dh_trace_ln3d": "Drillhole trace (plan view)",
    "geochem_rockchip_pt": "Rock chip (posted, not gridded)",
    "geol_stock_footprint_pl": "Modelled stock footprint (plan)",
    "bm_pit_shell_pl": "Pit shells (illustrative RPEEE; constrained by permit, protection forest,\n"
    "river buffer and neighbouring IUP)",
    "permit_boundary_pl": "Permit boundary (SRGI2013 corners)",
    "land_neighbourpermit_pl": "Neighbouring permit (synthetic)",
    "land_parcel_pl": "Land parcels (synthetic, TM-3 source)",
    "land_spatialplan_pl": "Spatial plan zones (synthetic RTRW-style)",
    "land_forest_pl": (
        "Forest-area status (synthetic)\nPPKH = Persetujuan Penggunaan Kawasan Hutan\n"
        "(forest-area use approval)"
    ),
    "target_prospectivity": "Prospectivity (fuzzy gamma, 0 low - 1 high)",
}
CU_EDGES = (0.0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 1e9)  # Cu %, doubling classes from 0.05


def rgba(hex_colour: str, alpha: int = 255) -> QColor:
    """``#rrggbb`` as a QColor."""
    c = QColor(hex_colour)
    c.setAlpha(alpha)
    return c


# -- layer styling ---------------------------------------------------------------------------


def style_layer(layer: QgsVectorLayer, name: str) -> None:
    """Style one vector layer: code for the classified layers, the repository QML otherwise."""
    if name == "dh_composite_pt3d":
        ranges = []
        ramp = QgsGradientColorRamp(rgba("#440154"), rgba("#fde725"))
        n = len(CU_EDGES) - 1
        for i, (lo, hi) in enumerate(itertools.pairwise(CU_EDGES)):
            sym = QgsMarkerSymbol.createSimple(
                {"name": "circle", "size": "0.9", "outline_style": "no"}
            )
            sym.setColor(ramp.color(i / (n - 1)))
            label = (
                f"< {CU_EDGES[1]:g}"
                if i == 0
                else (f">= {lo:g}" if i == n - 1 else f"{lo:g} - {hi:g}")
            )
            ranges.append(QgsRendererRange(lo, hi, sym, f"Cu {label} %"))
        renderer = QgsGraduatedSymbolRenderer("cu_pct", ranges)
        # draw the high grades last, so the low-grade majority does not bury them
        renderer.setOrderBy(
            QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause("cu_pct", True)])
        )
        renderer.setOrderByEnabled(True)
        layer.setRenderer(renderer)
    elif name == "land_forest_pl":
        cats = []
        for code, (label, colour) in FOREST.items():
            sym = QgsFillSymbol.createSimple(
                {"color": colour, "outline_color": "#555555", "outline_width": "0.2"}
            )
            sym.setOpacity(0.55)
            cats.append(QgsRendererCategory(code, sym, label))
        layer.setRenderer(QgsCategorizedSymbolRenderer("code", cats))
    elif name == "bm_pit_shell_pl":
        cats = []
        for shell_id, (label, colour, line) in PIT_SHELLS.items():
            sym = QgsFillSymbol.createSimple(
                {
                    "style": "no",
                    "outline_color": colour,
                    "outline_width": "0.6",
                    "outline_style": line,
                }
            )
            cats.append(QgsRendererCategory(shell_id, sym, label))
        layer.setRenderer(QgsCategorizedSymbolRenderer("shell_id", cats))
    elif name == "land_spatialplan_pl":
        layer.setRenderer(
            _single(
                QgsFillSymbol.createSimple(
                    {
                        "style": "no",
                        "outline_color": "#6a3d9a",
                        "outline_width": "0.3",
                        "outline_style": "dash",
                    }
                )
            )
        )
    elif name == "land_neighbourpermit_pl":
        layer.setRenderer(
            _single(
                QgsFillSymbol.createSimple(
                    {"color": "#9e9e9e", "outline_color": "#424242", "outline_width": "0.4"}
                )
            )
        )
        layer.renderer().symbol().setOpacity(0.35)
    elif name == "land_parcel_pl":
        layer.setRenderer(
            _single(
                QgsFillSymbol.createSimple(
                    {"color": "#ff7f00", "outline_color": "#b35900", "outline_width": "0.2"}
                )
            )
        )
    elif name == "dh_trace_ln3d":
        layer.setRenderer(
            _single(QgsLineSymbol.createSimple({"line_color": "#7f7f7f", "line_width": "0.25"}))
        )
    elif name == "geochem_rockchip_pt":
        layer.setRenderer(
            _single(
                QgsMarkerSymbol.createSimple(
                    {
                        "name": "triangle",
                        "color": "#1b7837",
                        "size": "2.2",
                        "outline_color": "white",
                        "outline_width": "0.2",
                    }
                )
            )
        )
    elif name == "geochem_soil_pt":
        layer.setRenderer(
            _single(
                QgsMarkerSymbol.createSimple(
                    {"name": "circle", "color": "#b0b0b0", "size": "0.8", "outline_style": "no"}
                )
            )
        )
    elif name == "geol_stock_contour_ln":
        layer.setRenderer(
            _single(QgsLineSymbol.createSimple({"line_color": "#9467bd", "line_width": "0.15"}))
        )
    elif name == "target_drill_pl":
        layer.setRenderer(
            _single(
                QgsFillSymbol.createSimple(
                    {"style": "no", "outline_color": "#0b3d91", "outline_width": "0.9"}
                )
            )
        )
        fmt = QgsTextFormat()
        fmt.setFont(QFont(FONT_FAMILY, 11, QFont.Weight.Bold))
        fmt.setSize(11)
        fmt.setColor(rgba("#0b3d91"))
        fmt.buffer().setEnabled(True)
        fmt.buffer().setSize(1.0)
        settings = QgsPalLayerSettings()
        settings.fieldName = "target_id"
        settings.setFormat(fmt)
        settings.placement = Qgis.LabelPlacement.OverPoint
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)
    else:  # permit_boundary_pl, permit_vertex_pt, dh_collar_pt3d, geol_stock_footprint_pl
        qml = STYLES / f"{name}.qml"
        message, ok = layer.loadNamedStyle(str(qml))
        if not ok:
            raise RuntimeError(f"style {qml.name} failed to load: {message}")
        if name == "permit_boundary_pl":
            layer.setRenderer(
                _single(
                    QgsFillSymbol.createSimple(
                        {
                            "style": "no",
                            "outline_color": "#b00020",
                            "outline_width": "0.8",
                            "outline_style": "dash",
                        }
                    )
                )
            )


def force_label_font(layer: QgsVectorLayer) -> None:
    """Replace the font of a layer's simple labelling (the repository QML names Arial)."""
    labeling = layer.labeling()
    if labeling is None or labeling.type() != "simple":
        return
    settings = labeling.settings()
    fmt = settings.format()
    font = QFont(fmt.font())
    font.setFamily(FONT_FAMILY)
    fmt.setFont(font)
    fmt.setNamedStyle("")
    settings.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))


def _single(symbol):  # type: ignore[no-untyped-def]
    from qgis.core import QgsSingleSymbolRenderer

    return QgsSingleSymbolRenderer(symbol)


def style_raster(layer: QgsRasterLayer) -> None:
    """Prospectivity 0..1 on a yellow-orange-red ramp, half transparent over the base layers."""
    shader = QgsRasterShader()
    ramp = QgsColorRampShader(0.0, 1.0)
    ramp.setColorRampType(QgsColorRampShader.Interpolated)
    ramp.setColorRampItemList(
        [
            QgsColorRampShader.ColorRampItem(0.0, rgba("#ffffcc"), "0.0 low"),
            QgsColorRampShader.ColorRampItem(0.5, rgba("#fd8d3c"), "0.5"),
            QgsColorRampShader.ColorRampItem(1.0, rgba("#800026"), "1.0 high"),
        ]
    )
    legend_settings = QgsColorRampLegendNodeSettings()
    legend_settings.setUseContinuousLegend(True)
    legend_settings.setMinimumLabel("0 (low)")
    legend_settings.setMaximumLabel("1 (high)")
    ramp.setLegendSettings(legend_settings)
    shader.setRasterShaderFunction(ramp)
    layer.setRenderer(QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader))
    layer.renderer().setOpacity(0.85)


# -- project ---------------------------------------------------------------------------------


def build_project(gpkg: Path, raster: Path, out: Path) -> tuple[QgsProject, dict]:
    """Load, style and group the layers; write the themes; save ``out`` with relative paths."""
    project = QgsProject.instance()
    project.clear()
    project.setTitle("porphyry-geomodel: Bukit Hijau (synthetic, fictional)")
    crs = QgsCoordinateReferenceSystem(UTM_EPSG)
    if not crs.isValid():
        raise RuntimeError(f"{UTM_EPSG} is unknown to this QGIS/PROJ installation")
    project.setCrs(crs)
    project.setFilePathStorage(Qgis.FilePathType.Relative)
    project.viewSettings().setMapScales([float(s) for s in STANDARD_SCALES])
    project.viewSettings().setUseProjectScales(True)
    root = project.layerTreeRoot()
    groups: dict[str, object] = {}
    layers: dict[str, object] = {}

    def group(name: str):  # type: ignore[no-untyped-def]
        if name not in groups:
            groups[name] = root.addGroup(name)
        return groups[name]

    for name, grp in VECTORS:
        layer = QgsVectorLayer(f"{gpkg}|layername={name}", name, "ogr")
        if not layer.isValid():
            raise RuntimeError(f"layer {name} is not in {gpkg}")
        style_layer(layer, name)
        force_label_font(layer)
        project.addMapLayer(layer, False)
        group(grp).addLayer(layer)
        layers[name] = layer
    rlayer = QgsRasterLayer(str(raster), RASTER[0])
    if not rlayer.isValid():
        raise RuntimeError(f"raster {raster} could not be read")
    style_raster(rlayer)
    project.addMapLayer(rlayer, False)
    group(RASTER[2]).addLayer(rlayer)
    layers[RASTER[0]] = rlayer

    model = QgsLayerTreeModel(root)
    for theme, visible in THEMES.items():
        for name, layer in layers.items():
            node = root.findLayer(layer.id())
            node.setItemVisibilityChecked(name in visible)
        record = QgsMapThemeCollection.createThemeFromCurrentState(root, model)
        project.mapThemeCollection().insert(theme, record)
    # leave the canvas state as the permit overview
    for name, layer in layers.items():
        root.findLayer(layer.id()).setItemVisibilityChecked(name in THEMES["permit_overview"])
    return project, layers


# -- fonts -----------------------------------------------------------------------------------


def register_font() -> None:
    """Register DejaVu Sans from the matplotlib inside the QGIS Python; fail if it is missing.

    No system font is assumed and nothing falls back silently: a layout built on a machine
    without the family would print in whatever Qt picks instead.
    """
    import matplotlib

    ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name in FONT_FILES:
        if QFontDatabase.addApplicationFont(str(ttf / name)) < 0:
            raise RuntimeError(f"font {ttf / name} could not be registered")
    if FONT_FAMILY not in QFontDatabase.families():
        raise RuntimeError(f"font family {FONT_FAMILY!r} is not available after registration")


# -- layouts ---------------------------------------------------------------------------------


def standard_scale_at_least(scale: float) -> int:
    """The smallest standard print scale that is not smaller than ``scale`` (a denominator)."""
    for s in STANDARD_SCALES:
        if s >= scale * (1.0 - 1e-9):
            return s
    raise ValueError(
        f"1:{scale:,.0f} is beyond the largest standard scale 1:{STANDARD_SCALES[-1]:,}"
    )


def bar_length_m(scale: int, max_paper_mm: float = 50.0) -> float:
    """Longest 1, 2 or 5 times a power of ten metres whose paper length stays within the limit."""
    limit_m = max_paper_mm / 1000.0 * scale
    power = 10.0 ** math.floor(math.log10(limit_m))
    return max(m * power for m in (1.0, 2.0, 5.0, 10.0) if m * power <= limit_m + 1e-9)


def _text_format(size: float, bold: bool = False) -> QgsTextFormat:
    fmt = QgsTextFormat()
    fmt.setFont(QFont(FONT_FAMILY, int(size), QFont.Weight.Bold if bold else QFont.Weight.Normal))
    fmt.setSize(size)
    fmt.setColor(QColor("black"))
    return fmt


def _label(layout, item_id, text, x, y, w, h, size, bold=False, frame=False):  # type: ignore[no-untyped-def]
    item = QgsLayoutItemLabel(layout)
    item.setId(item_id)
    item.setText(text)
    item.setTextFormat(_text_format(size, bold))
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    item.attemptResize(QgsLayoutSize(w, h, MM))
    if frame:
        item.setFrameEnabled(True)
        item.setFrameStrokeWidth(QgsLayoutMeasurement(0.2, MM))
        item.setMarginX(1.2)
        item.setMarginY(0.8)
    layout.addLayoutItem(item)
    return item


def _legend_styles(legend) -> None:  # type: ignore[no-untyped-def]
    """Set the font of every legend component explicitly."""
    for style, size, bold in (
        (QgsLegendStyle.Style.Title, 11, True),
        (QgsLegendStyle.Style.Group, 9, True),
        (QgsLegendStyle.Style.Subgroup, 8, True),
        (QgsLegendStyle.Style.Symbol, 8, False),
        (QgsLegendStyle.Style.SymbolLabel, 8, False),
    ):
        legend.rstyle(style).setTextFormat(_text_format(size, bold))


def _arrow(layout, item_id, ox, oy, length, angle_deg, colour, dash=False, width=0.5):  # type: ignore[no-untyped-def]
    """An arrow from ``(ox, oy)`` mm, ``length`` mm long, ``angle_deg`` clockwise from page up."""
    a = math.radians(angle_deg)
    tip = QPointF(ox + length * math.sin(a), oy - length * math.cos(a))
    line = QgsLayoutItemPolyline(QPolygonF([QPointF(ox, oy), tip]), layout)
    line.setId(item_id)
    props = {"line_color": colour, "line_width": str(width)}
    if dash:
        props["line_style"] = "dash"
    line.setSymbol(QgsLineSymbol.createSimple(props))
    line.setEndMarker(QgsLayoutItemPolyline.MarkerMode.ArrowHead)
    line.setArrowHeadFillColor(QColor(colour))
    line.setArrowHeadStrokeColor(QColor(colour))
    line.setArrowHeadWidth(2.2)
    layout.addLayoutItem(line)
    return tip


def _orientation(layout, note, x, y):  # type: ignore[no-untyped-def]
    """North diagram: true, grid, magnetic and mine north from the pipeline's own angles.

    Convergence and declination are tiny, so they are drawn 12 times too large (stated in the
    note), as on the matplotlib sheets; the mine-grid rotation is true to size.
    """
    k = 12.0
    ox, oy, length = x + 14.0, y + 33.0, 26.0
    conv, decl, rot = note["convergence_deg"], note["declination_deg"], note["mine_rotation_deg"]
    for item_id, label, angle, colour, dash, frac, dx in (
        ("orientation_tn", "TN", 0.0, "#000000", False, 1.0, -6.0),
        ("orientation_gn", "GN", conv * k, "#1f5fa8", False, 0.8, -6.0),
        ("orientation_mn", "MN", decl * k, "#b00020", True, 0.9, 1.0),
        ("orientation_mine", "Mine N", rot + conv * k, "#444444", True, 0.9, 1.0),
    ):
        tip = _arrow(layout, item_id, ox, oy, length * frac, angle, colour, dash)
        _label(layout, f"{item_id}_label", label, tip.x() + dx, tip.y() - 4.5, 16, 4, 7)
    text = (
        "North directions\nTN true north\n"
        f"GN UTM grid north: convergence {conv:+.3f} deg\n"
        f"MN magnetic north: declination {decl:+.2f} deg ({note['model']}, {note['date']}; "
        "east positive)\n"
        f"Mine N: {rot:+.2f} deg from GN (true size)\n"
        f"Convergence and declination drawn x{k:g}.\n"
        "Compass readings are unreliable near magnetite: use a gyro.\n"
        f"Topography: {note['topography']}"
    )
    _label(layout, "orientation_note", text, x + 38.0, y, 58.0, 40.0, 6)


def _title_block(layout, sheet_text, date_text, y=273.0):  # type: ignore[no-untyped-def]
    """Bottom strip: project, sheet, scale ratio, CRS and grids, source, date."""
    h = 20.0
    box = QgsLayoutItemShape(layout)
    box.setId("title_block")
    box.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    box.setSymbol(
        QgsFillSymbol.createSimple(
            {"style": "no", "outline_color": "#000000", "outline_width": "0.5"}
        )
    )
    box.attemptMove(QgsLayoutPoint(10, y, MM))
    box.attemptResize(QgsLayoutSize(400, h, MM))
    layout.addLayoutItem(box)
    scale = "[% format_number(round(map_get(item_variables('main_map'), 'map_scale')), 0) %]"
    cells = (
        ("tb_project", f"PROJECT\n{PROJECT_LINE}", 10, 80, 7, False),
        ("tb_sheet", f"SHEET\n{sheet_text}", 90, 30, 8, False),
        ("tb_scale", f"SCALE (A3)  1:{scale}", 120, 65, 9, True),
        ("tb_crs", f"COORDINATE SYSTEM AND GRIDS\n{UTM_NOTE}", 185, 115, 6, False),
        ("tb_source", f"DATA SOURCE\n{SOURCE_LINE}", 300, 75, 6, False),
        ("tb_date", f"DATE\n{date_text}", 375, 35, 8, False),
    )
    for item_id, text, x, w, size, bold in cells:
        _label(layout, item_id, text, x, y, w, h, size, bold, frame=True)


def _furniture(
    layout,
    project,
    layers,
    theme,
    map_item,
    title,
    subtitle,
    sheet_text,
    note,
    date_text,
    orientation_xy,
):  # type: ignore[no-untyped-def]
    """Title, disclaimer, legend, scale bar, north arrow, north diagram and title block."""
    _label(layout, "title", title, 10, 8, 285, 12, 20, bold=True)
    _label(layout, "subtitle", subtitle, 10, 21, 285, 8, 11)
    _label(layout, "disclaimer", DISCLAIMER, 300, 8, 110, 8, 12, bold=True)
    _title_block(layout, sheet_text, date_text)

    legend = QgsLayoutItemLegend(layout)
    legend.setId("legend")
    legend.setTitle("Legend")
    legend.setLinkedMap(map_item)
    legend.setSyncMode(Qgis.LegendSyncMode.Manual)
    _legend_styles(legend)
    legend_root = legend.model().rootGroup()
    legend_root.clear()
    for name in LEGEND_ORDER[theme]:
        node = legend_root.addLayer(layers[name])
        node.setCustomProperty("legend/title-label", LEGEND_LABELS[name])
        if name == "target_prospectivity":  # the title carries the ramp; drop the raster's nodes
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, [])
    legend.attemptMove(QgsLayoutPoint(312, 35, MM))
    layout.addLayoutItem(legend)

    bar = QgsLayoutItemScaleBar(layout)
    bar.setId("scale_bar")
    bar.setLinkedMap(map_item)
    bar.setStyle("Single Box")
    bar.setUnits(Qgis.DistanceUnit.Meters)
    bar.setNumberOfSegments(2)
    bar.setNumberOfSegmentsLeft(0)
    fixed = layout.customProperty("bar_segment_m")
    if fixed:  # a fixed scale: two round segments, true at A3
        bar.setSegmentSizeMode(Qgis.ScaleBarSegmentSizeMode.Fixed)
        bar.setUnitsPerSegment(float(fixed))
    else:  # atlas: the scale changes from page to page, so the bar is fitted to 40-52 mm
        bar.setSegmentSizeMode(Qgis.ScaleBarSegmentSizeMode.FitWidth)
        bar.setMinimumBarWidth(40)
        bar.setMaximumBarWidth(52)
    bar.setUnitLabel("m")
    bar.setTextFormat(_text_format(8))
    bar.attemptMove(QgsLayoutPoint(124, 281, MM))
    layout.addLayoutItem(bar)

    arrow = QgsLayoutItemPicture(layout)
    arrow.setId("north_arrow")
    arrow.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    arrow.setLinkedMap(map_item)
    arrow.setNorthMode(QgsLayoutItemPicture.NorthMode.GridNorth)
    arrow.attemptMove(QgsLayoutPoint(396, 32, MM))
    arrow.attemptResize(QgsLayoutSize(14, 14, MM))
    layout.addLayoutItem(arrow)
    _orientation(layout, note, *orientation_xy)


def _grid_annotations(grid, sides, position) -> None:  # type: ignore[no-untyped-def]
    for side in (
        Qgis.MapGridBorderSide.Left,
        Qgis.MapGridBorderSide.Right,
        Qgis.MapGridBorderSide.Top,
        Qgis.MapGridBorderSide.Bottom,
    ):
        if side in sides:
            grid.setAnnotationDisplay(QgsLayoutItemMapGrid.DisplayMode.ShowAll, side)
            grid.setAnnotationPosition(position, side)
            vertical = side in (Qgis.MapGridBorderSide.Left, Qgis.MapGridBorderSide.Right)
            grid.setAnnotationDirection(
                Qgis.MapGridAnnotationDirection.Vertical
                if vertical
                else Qgis.MapGridAnnotationDirection.Horizontal,
                side,
            )
        else:
            grid.setAnnotationDisplay(QgsLayoutItemMapGrid.DisplayMode.HideAll, side)


def _map_item(layout, theme, x, y, w, h, interval, geo_step_arcsec):  # type: ignore[no-untyped-def]
    """Map item with the UTM grid (annotated left and bottom) and the DMS graticule (top, right).

    ``interval`` and ``geo_step_arcsec`` may be an expression (a string, data-defined) so that an
    atlas keeps about 4 to 5 cm between lines at whatever standard scale a page lands on.
    """
    item = QgsLayoutItemMap(layout)
    item.setId("main_map")
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    item.attemptResize(QgsLayoutSize(w, h, MM))
    item.setFrameEnabled(True)
    item.setFollowVisibilityPreset(True)
    item.setFollowVisibilityPresetName(theme)
    item.setCrs(QgsCoordinateReferenceSystem(UTM_EPSG))
    layout.addLayoutItem(item)

    grid = QgsLayoutItemMapGrid("utm_grid", item)
    grid.setCrs(QgsCoordinateReferenceSystem(UTM_EPSG))
    grid.setEnabled(True)
    grid.setStyle(Qgis.MapGridStyle.Lines)
    grid.setLineSymbol(QgsLineSymbol.createSimple({"line_color": "#8c8c8c", "line_width": "0.12"}))
    grid.setAnnotationEnabled(True)
    grid.setAnnotationFormat(Qgis.MapGridAnnotationFormat.Decimal)
    grid.setAnnotationPrecision(0)
    grid.setAnnotationTextFormat(_text_format(7))
    _grid_annotations(
        grid,
        (Qgis.MapGridBorderSide.Left, Qgis.MapGridBorderSide.Bottom),
        Qgis.MapGridAnnotationPosition.OutsideMapFrame,
    )
    grid.setFrameStyle(Qgis.MapGridFrameStyle.Zebra)
    grid.setFrameWidth(1.5)
    grid.setFramePenSize(0.2)
    grid.setAnnotationFrameDistance(1.5)
    _set_interval(
        grid,
        interval,
        1.0,
        QgsLayoutObject.DataDefinedProperty.MapGridIntervalX,
        QgsLayoutObject.DataDefinedProperty.MapGridIntervalY,
    )
    item.grids().addGrid(grid)

    geo = QgsLayoutItemMapGrid("geo_grid", item)
    geo.setCrs(QgsCoordinateReferenceSystem(GEO_EPSG))
    geo.setEnabled(True)
    geo.setStyle(Qgis.MapGridStyle.Lines)
    geo.setLineSymbol(
        QgsLineSymbol.createSimple(
            {"line_color": "#1f5fa8", "line_width": "0.15", "line_style": "dash"}
        )
    )
    geo.setAnnotationEnabled(True)
    geo.setAnnotationFormat(Qgis.MapGridAnnotationFormat.DegreeMinuteSecond)
    geo.setAnnotationPrecision(0)
    geo.setAnnotationTextFormat(_text_format(7))
    geo.setAnnotationFrameDistance(1.5)
    _grid_annotations(
        geo,
        (Qgis.MapGridBorderSide.Top, Qgis.MapGridBorderSide.Right),
        Qgis.MapGridAnnotationPosition.OutsideMapFrame,
    )
    geo.setFrameStyle(Qgis.MapGridFrameStyle.NoFrame)
    _set_interval(
        geo,
        geo_step_arcsec,
        1.0 / 3600.0,
        QgsLayoutObject.DataDefinedProperty.MapGridIntervalX,
        QgsLayoutObject.DataDefinedProperty.MapGridIntervalY,
    )
    item.grids().addGrid(geo)
    return item


def _set_interval(grid, value, factor, prop_x, prop_y) -> None:  # type: ignore[no-untyped-def]
    """A fixed interval, or a data-defined one when ``value`` is an expression string."""
    if isinstance(value, str):
        expr = f"({value}) * {factor!r}" if factor != 1.0 else value
        grid.setIntervalX(1.0)
        grid.setIntervalY(1.0)
        grid.dataDefinedProperties().setProperty(prop_x, QgsProperty.fromExpression(expr))
        grid.dataDefinedProperties().setProperty(prop_y, QgsProperty.fromExpression(expr))
    else:
        grid.setIntervalX(value * factor)
        grid.setIntervalY(value * factor)


def _nice(value: float) -> float:
    power = 10 ** math.floor(math.log10(value))
    return max(m * power for m in (1, 2, 5, 10) if m * power <= value)


def _scale_case(table: dict[int, float]) -> str:
    """QGIS expression: the ``table`` value of the first standard scale at or above the scale."""
    whens = " ".join(f"WHEN @map_scale <= {s} THEN {v}" for s, v in sorted(table.items()))
    return f"CASE {whens} ELSE {table[max(table)]} END"


def build_permit_layout(project, layers, note, date_text) -> QgsPrintLayout:  # type: ignore[no-untyped-def]
    """A3 landscape permit map at a standard scale, with the vertex table."""
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("permit_a3")
    layout.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Orientation.Landscape)
    map_item = _map_item(layout, "permit_overview", 18, 36, MAP_W, MAP_H, 500, 30)
    extent = layers["permit_boundary_pl"].extent()
    extent.scale(1.02)
    map_item.zoomToExtent(extent)
    scale = standard_scale_at_least(map_item.scale())
    map_item.setScale(scale)  # snap to the standard scale, keeping the centre
    layout.renderContext().setPredefinedScales([float(s) for s in STANDARD_SCALES])
    layout.setCustomProperty("bar_segment_m", bar_length_m(scale) / 2.0)  # read by _furniture
    for grid in map_item.grids().asList():
        step = (
            GRID_INTERVAL_M[scale] if grid.name() == "utm_grid" else GEO_STEP_ARCSEC[scale] / 3600.0
        )
        grid.setIntervalX(step)
        grid.setIntervalY(step)
    _furniture(
        layout,
        project,
        layers,
        "permit_overview",
        map_item,
        "Permit map: fictional IUP-style exploration permit",
        "Permit boundary, synthetic land overlays, drill collars and ranked targets "
        "(Bukit Hijau, synthetic)",
        "Permit map",
        note,
        date_text,
        (312, 226),
    )
    table = QgsLayoutItemAttributeTable(layout)
    table.setSource(QgsLayoutItemAttributeTable.LayerAttributes)
    table.setVectorLayer(layers["permit_vertex_pt"])
    columns = []
    for field, heading, width in (
        ("vertex_no", "No", 7),
        ("lon_dms", "Lon (SRGI2013)", 25),
        ("lat_dms", "Lat (SRGI2013)", 25),
        ("easting_utm", "E (UTM 50S)", 18),
        ("northing_utm", "N (UTM 50S)", 20),
    ):
        col = QgsLayoutTableColumn()
        col.setAttribute(field)
        col.setHeading(heading)
        col.setWidth(width)
        columns.append(col)
    table.setColumns(columns)
    table.setMaximumNumberOfFeatures(20)
    table.setHeaderTextFormat(_text_format(7, bold=True))
    table.setContentTextFormat(_text_format(7))
    layout.addMultiFrame(table)
    frame = QgsLayoutFrame(layout, table)
    frame.setId("vertex_table")
    frame.attemptMove(QgsLayoutPoint(312, 172, MM))
    frame.attemptResize(QgsLayoutSize(95, 50, MM))
    table.addFrame(frame)
    _label(
        layout, "vertex_table_title", "Permit corner coordinates", 312, 165, 100, 6, 9, bold=True
    )
    layout.setReferenceMap(map_item)
    project.layoutManager().addLayout(layout)
    return layout


def build_atlas_layout(project, layers, note, date_text) -> QgsPrintLayout:  # type: ignore[no-untyped-def]
    """A3 landscape atlas: one page per drill target, sorted by rank, at standard scales."""
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("target_atlas_a3")
    layout.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Orientation.Landscape)
    interval = _scale_case(GRID_INTERVAL_M)
    geo_step = _scale_case(GEO_STEP_ARCSEC)
    map_item = _map_item(layout, "target_atlas", 18, 36, MAP_W, MAP_H, interval, geo_step)
    map_item.setAtlasDriven(True)
    layout.renderContext().setPredefinedScales([float(s) for s in STANDARD_SCALES])
    map_item.setAtlasScalingMode(QgsLayoutItemMap.AtlasScalingMode.Predefined)
    map_item.setAtlasMargin(0.6)
    map_item.zoomToExtent(layers["target_drill_pl"].extent())
    _furniture(
        layout,
        project,
        layers,
        "target_atlas",
        map_item,
        'Drill target [% "target_id" %] (rank [% "rank" %])',
        "Prospectivity (fuzzy gamma overlay, synthetic)",
        "Atlas page [% @atlas_featurenumber %] of [% @atlas_totalfeatures %]",
        note,
        date_text,
        (312, 146),
    )
    _label(
        layout,
        "target_facts",
        'Area: [% format_number("area_ha", 1) %] ha     '
        'Mean score: [% format_number("score", 2) %] '
        '(max [% format_number("max_score", 2) %])',
        312,
        196,
        100,
        6,
        10,
        bold=True,
    )
    rationale = _label(layout, "target_rationale", '[% "rationale" %]', 312, 204, 98, 62, 9)
    rationale.setVAlign(Qt.AlignmentFlag.AlignTop)
    atlas = layout.atlas()
    atlas.setCoverageLayer(layers["target_drill_pl"])
    atlas.setPageNameExpression('"target_id"')
    atlas.setFilenameExpression('"target_id"')
    atlas.setSortFeatures(True)
    atlas.setSortExpression('"rank"')
    atlas.setEnabled(True)
    layout.setReferenceMap(map_item)
    project.layoutManager().addLayout(layout)
    return layout


def scrub_project(path: Path) -> None:
    """Make the saved ``.qgz`` portable: no absolute path, no account name.

    QGIS keeps the atlas coverage layer's source as an absolute path (a fallback to its layer id)
    and the saving user's login in the root element. Neither belongs in a committed file.
    """
    path = path.resolve()
    with zipfile.ZipFile(path) as zin:
        members = {name: zin.read(name) for name in zin.namelist()}
    qgs = next(name for name in members if name.endswith(".qgs"))
    text = members[qgs].decode("utf-8")
    up = os.path.relpath(ROOT, path.parent).replace("\\", "/")
    pattern = re.escape(str(ROOT)) + r"[\\/]((?:[\w .-]+[\\/])*)"
    text = re.sub(pattern, lambda m: f"{up}/" + m.group(1).replace("\\", "/"), text)
    text = re.sub(r'saveUser(Full)?="[^"]*"', lambda m: f'saveUser{m.group(1) or ""}=""', text)
    leftovers = re.findall(r'(?<![A-Za-z])[A-Za-z]:[\\/][^"<]{0,60}', text)
    if leftovers:
        raise RuntimeError(f"absolute paths left in the project: {leftovers[:3]}")
    members[qgs] = text.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, data in members.items():
            zout.writestr(name, data)


# -- render ----------------------------------------------------------------------------------


def render(project, layouts, out_dir: Path, dpi: int) -> list[Path]:  # type: ignore[no-untyped-def]
    """Export the permit sheet (PNG and PDF) and the atlas (one PNG per target and one PDF)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    permit, atlas_layout = layouts
    settings = QgsLayoutExporter.ImageExportSettings()
    settings.dpi = dpi
    exporter = QgsLayoutExporter(permit)
    path = out_dir / "permit_a3.png"
    result = exporter.exportToImage(str(path), settings)
    if result != QgsLayoutExporter.ExportResult.Success:
        raise RuntimeError(f"permit layout export failed: {result}")
    written.append(path)
    pdf_settings = QgsLayoutExporter.PdfExportSettings()
    pdf_settings.dpi = 150
    pdf_settings.textRenderFormat = Qgis.TextRenderFormat.AlwaysText  # embed the font as text
    permit_pdf = out_dir / "permit_a3.pdf"
    result = exporter.exportToPdf(str(permit_pdf), pdf_settings)
    if result != QgsLayoutExporter.ExportResult.Success:
        raise RuntimeError(f"permit PDF export failed: {result}")
    written.append(permit_pdf)

    atlas = atlas_layout.atlas()
    atlas.beginRender()
    ok = atlas.first()
    while ok:
        name = atlas.currentFilename() or f"page_{atlas.currentFeatureNumber() + 1}"
        page = QgsLayoutExporter(atlas.layout())
        target = out_dir / f"atlas_{name}.png"
        result = page.exportToImage(str(target), settings)
        if result != QgsLayoutExporter.ExportResult.Success:
            raise RuntimeError(f"atlas page {name} export failed: {result}")
        written.append(target)
        ok = atlas.next()
    atlas.endRender()

    pdf = out_dir / "target_atlas_a3.pdf"
    result, error = QgsLayoutExporter.exportToPdf(atlas, str(pdf), pdf_settings)
    if result != QgsLayoutExporter.ExportResult.Success:
        raise RuntimeError(f"atlas PDF export failed: {result} {error}")
    written.append(pdf)
    return written


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns a process exit code."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--gpkg", type=Path, default=ROOT / "outputs/gis/porphyry_geomodel.gpkg")
    parser.add_argument("--raster", type=Path, default=None, help="default: next to the GeoPackage")
    parser.add_argument("--out", type=Path, default=QGIS_DIR / PROJECT_NAME)
    parser.add_argument("--renders", type=Path, default=QGIS_DIR / "renders")
    parser.add_argument(
        "--orientation",
        type=Path,
        default=ROOT / "outputs/maps/orientation.json",
        help="angles of the north diagram, written by `pgm maps`",
    )
    parser.add_argument(
        "--date", default=datetime.date.today().isoformat(), help="title block date"
    )
    parser.add_argument(
        "--dpi", type=int, default=110, help="PNG preview; the PDF is the print file"
    )
    parser.add_argument("--no-render", action="store_true")
    args = parser.parse_args(argv)
    gpkg = args.gpkg.resolve()
    raster = (args.raster or gpkg.parent / RASTER[1]).resolve()
    for p in (gpkg, raster, args.orientation):
        if not p.exists():
            print(f"missing {p}: run `uv run pgm all --config configs/default.yaml` first")
            return 2
    note = json.loads(args.orientation.read_text(encoding="utf-8"))
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QgsApplication([], True)
    app.initQgis()
    try:
        register_font()
        project, layers = build_project(gpkg, raster, args.out)
        layouts = (
            build_permit_layout(project, layers, note, args.date),
            build_atlas_layout(project, layers, note, args.date),
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        if not project.write(str(args.out.resolve())):
            raise RuntimeError(f"could not write {args.out}")
        scrub_project(args.out)
        print(f"project written: {args.out} (QGIS {Qgis.version()})")
        if not args.no_render:
            for f in render(project, layouts, args.renders.resolve(), args.dpi):
                print(f"rendered: {f}")
    finally:
        app.exitQgis()
    return 0


if __name__ == "__main__":
    sys.exit(main())
