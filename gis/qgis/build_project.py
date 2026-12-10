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
2. adds two print layouts: ``permit_a3`` (A3 landscape permit map: title, legend, scale bar,
   north arrow, SRGI2013 / UTM 50S coordinate grid, permit vertex table) and ``target_atlas_a3``
   (the same furniture, an atlas with one page per drill target);
3. renders both to ``gis/qgis/renders/`` (PNG, plus one PDF for the atlas).

A project saved by QGIS 4 may not open in QGIS 3.x: see ``gis/qgis/README.md``.
Data are synthetic and the location is fictional (ADR-0003).
"""

import argparse
import itertools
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
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLayoutTableColumn,
    QgsLineSymbol,
    QgsMapLayerLegendUtils,
    QgsMapThemeCollection,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSingleBandPseudoColorRenderer,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QLocale, Qt
from qgis.PyQt.QtGui import QColor, QFont

ROOT = Path(__file__).resolve().parents[2]
QGIS_DIR = ROOT / "gis" / "qgis"
STYLES = ROOT / "gis" / "styles"
PROJECT_NAME = "porphyry_geomodel.qgz"
UTM_EPSG = "EPSG:9490"  # SRGI2013 / UTM zone 50S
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
FOREST = {
    "HPT": ("Limited production forest (PPKH needed)", "#f2c14e"),
    "HP": ("Production forest (borrow-use approval held)", "#8bc34a"),
    "HL": ("Protection forest (open-pit mining prohibited)", "#2e7d32"),
}
LEGEND_LABELS = {
    "target_drill_pl": "Ranked drill target (T01 = best)",
    "dh_collar_pt3d": "Drillhole collar",
    "dh_composite_pt3d": "Drill composites by Cu (%), doubling classes",
    "dh_trace_ln3d": "Drillhole trace (plan view)",
    "geochem_rockchip_pt": "Rock chip (posted, not gridded)",
    "geol_stock_footprint_pl": "Modelled stock footprint (plan)",
    "permit_boundary_pl": "Permit boundary (SRGI2013 corners)",
    "land_neighbourpermit_pl": "Neighbouring permit (synthetic)",
    "land_parcel_pl": "Land parcels (synthetic, TM-3 source)",
    "land_spatialplan_pl": "Spatial plan zones (synthetic RTRW-style)",
    "land_forest_pl": "Forest-area status (synthetic)",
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
        fmt.setFont(QFont("Arial", 11, QFont.Weight.Bold))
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


# -- layouts ---------------------------------------------------------------------------------


def _text_format(size: float, bold: bool = False) -> QgsTextFormat:
    fmt = QgsTextFormat()
    fmt.setFont(QFont("Arial", int(size), QFont.Weight.Bold if bold else QFont.Weight.Normal))
    fmt.setSize(size)
    fmt.setColor(QColor("black"))
    return fmt


def _label(layout, item_id, text, x, y, w, h, size, bold=False):  # type: ignore[no-untyped-def]
    item = QgsLayoutItemLabel(layout)
    item.setId(item_id)
    item.setText(text)
    item.setTextFormat(_text_format(size, bold))
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    item.attemptResize(QgsLayoutSize(w, h, MM))
    layout.addLayoutItem(item)
    return item


def _furniture(layout, project, layers, theme, map_item, title, subtitle, interval):  # type: ignore[no-untyped-def]
    """Title, disclaimer, legend, scale bar, north arrow and the CRS note shared by both sheets."""
    _label(layout, "title", title, 10, 8, 300, 12, 20, bold=True)
    _label(layout, "subtitle", subtitle, 10, 21, 300, 8, 11)
    _label(layout, "disclaimer", DISCLAIMER, 300, 8, 110, 8, 12, bold=True)
    _label(
        layout,
        "crs_note",
        f"Coordinates: SRGI2013 / UTM zone 50S (EPSG:9490), metres; grid every {interval} m. "
        "Mine-grid coordinates are rotated from UTM (docs/geodesy.md).",
        10,
        284,
        300,
        6,
        8,
    )
    _label(
        layout,
        "source_note",
        "Source: porphyry-geomodel pipeline output (outputs/gis/porphyry_geomodel.gpkg), "
        "synthetic. Overlays are synthetic and illustrative. QGIS project: gis/qgis/.",
        10,
        290,
        300,
        6,
        8,
    )

    legend = QgsLayoutItemLegend(layout)
    legend.setId("legend")
    legend.setTitle("Legend")
    legend.setLinkedMap(map_item)
    legend.setSyncMode(Qgis.LegendSyncMode.Manual)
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
    bar.setSegmentSizeMode(Qgis.ScaleBarSegmentSizeMode.FitWidth)
    bar.setMinimumBarWidth(40)
    bar.setMaximumBarWidth(80)
    bar.setUnitLabel("m")
    bar.attemptMove(QgsLayoutPoint(18, 268, MM))
    layout.addLayoutItem(bar)

    arrow = QgsLayoutItemPicture(layout)
    arrow.setId("north_arrow")
    arrow.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    arrow.setLinkedMap(map_item)
    arrow.setNorthMode(QgsLayoutItemPicture.NorthMode.GridNorth)
    arrow.attemptMove(QgsLayoutPoint(396, 32, MM))
    arrow.attemptResize(QgsLayoutSize(18, 18, MM))
    layout.addLayoutItem(arrow)


def _map_item(layout, theme, x, y, w, h, interval):  # type: ignore[no-untyped-def]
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
    grid.setIntervalX(interval)
    grid.setIntervalY(interval)
    grid.setStyle(Qgis.MapGridStyle.Lines)
    grid.setLineSymbol(QgsLineSymbol.createSimple({"line_color": "#9a9a9a", "line_width": "0.12"}))
    grid.setAnnotationEnabled(True)
    grid.setAnnotationFormat(Qgis.MapGridAnnotationFormat.Decimal)
    grid.setAnnotationPrecision(0)
    grid.setAnnotationTextFormat(_text_format(7))
    for side in (Qgis.MapGridBorderSide.Left, Qgis.MapGridBorderSide.Right):
        grid.setAnnotationPosition(Qgis.MapGridAnnotationPosition.OutsideMapFrame, side)
        grid.setAnnotationDirection(Qgis.MapGridAnnotationDirection.Vertical, side)
    for side in (Qgis.MapGridBorderSide.Top, Qgis.MapGridBorderSide.Bottom):
        grid.setAnnotationPosition(Qgis.MapGridAnnotationPosition.OutsideMapFrame, side)
        grid.setAnnotationDirection(Qgis.MapGridAnnotationDirection.Horizontal, side)
    grid.setFrameStyle(Qgis.MapGridFrameStyle.Zebra)
    grid.setFrameWidth(1.5)
    grid.setFramePenSize(0.2)
    grid.setAnnotationFrameDistance(1.5)
    item.grids().addGrid(grid)
    return item


def _nice(value: float) -> float:
    power = 10 ** math.floor(math.log10(value))
    return max(m * power for m in (1, 2, 5, 10) if m * power <= value)


def build_permit_layout(project, layers) -> QgsPrintLayout:  # type: ignore[no-untyped-def]
    """A3 landscape permit map with the vertex table."""
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("permit_a3")
    layout.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Orientation.Landscape)
    map_item = _map_item(layout, "permit_overview", 18, 36, 250, 228, 500)
    extent = layers["permit_boundary_pl"].extent()
    extent.scale(1.08)
    map_item.zoomToExtent(extent)
    _furniture(
        layout,
        project,
        layers,
        "permit_overview",
        map_item,
        "Permit map: fictional IUP-style exploration permit",
        "Permit boundary, synthetic land overlays, drill collars and ranked targets "
        "(Bukit Hijau, synthetic)",
        500,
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
    frame.attemptMove(QgsLayoutPoint(312, 175, MM))
    frame.attemptResize(QgsLayoutSize(95, 50, MM))
    table.addFrame(frame)
    _label(
        layout, "vertex_table_title", "Permit corner coordinates", 312, 168, 100, 6, 9, bold=True
    )
    _label(
        layout,
        "scale_text",
        "Scale 1:[% round(map_get(item_variables('main_map'), 'map_scale')) %] (A3, 1:1 print)",
        110,
        270,
        100,
        5,
        8,
    )
    layout.setReferenceMap(map_item)
    project.layoutManager().addLayout(layout)
    return layout


def build_atlas_layout(project, layers) -> QgsPrintLayout:  # type: ignore[no-untyped-def]
    """A3 landscape atlas: one page per drill target, sorted by rank."""
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("target_atlas_a3")
    layout.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Orientation.Landscape)
    map_item = _map_item(layout, "target_atlas", 18, 36, 250, 228, 200)
    map_item.setAtlasDriven(True)
    map_item.setAtlasScalingMode(QgsLayoutItemMap.AtlasScalingMode.Auto)
    map_item.setAtlasMargin(0.6)
    map_item.zoomToExtent(layers["target_drill_pl"].extent())
    _furniture(
        layout,
        project,
        layers,
        "target_atlas",
        map_item,
        'Drill target [% "target_id" %] (rank [% "rank" %])',
        "Prospectivity (fuzzy gamma overlay, synthetic): "
        "page [% @atlas_featurenumber %] of [% @atlas_totalfeatures %]",
        200,
    )
    _label(
        layout,
        "target_facts",
        'Area: [% format_number("area_ha", 1) %] ha     '
        'Mean score: [% format_number("score", 2) %] '
        '(max [% format_number("max_score", 2) %])',
        312,
        205,
        100,
        6,
        10,
        bold=True,
    )
    rationale = _label(layout, "target_rationale", '[% "rationale" %]', 312, 213, 100, 55, 9)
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
    """Export the permit sheet and the atlas (one PNG per target and one PDF)."""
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
    pdf_settings = QgsLayoutExporter.PdfExportSettings()
    pdf_settings.dpi = 150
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
    parser.add_argument("--dpi", type=int, default=110)
    parser.add_argument("--no-render", action="store_true")
    args = parser.parse_args(argv)
    gpkg = args.gpkg.resolve()
    raster = (args.raster or gpkg.parent / RASTER[1]).resolve()
    for p in (gpkg, raster):
        if not p.exists():
            print(f"missing {p}: run `uv run pgm all --config configs/default.yaml` first")
            return 2
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QgsApplication([], True)
    app.initQgis()
    try:
        project, layers = build_project(gpkg, raster, args.out)
        layouts = (build_permit_layout(project, layers), build_atlas_layout(project, layers))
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
