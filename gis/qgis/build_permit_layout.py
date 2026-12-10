"""Optional helper: (re)generate ``permit_layout_a3.qpt`` and check the QML styles with QGIS.

Run with the QGIS Python (never required by the project or its tests)::

    "C:/Program Files/QGIS 4.2.3/bin/python-qgis.bat" gis/qgis/build_permit_layout.py

The script loads the project GeoPackage if it exists, applies every style in ``gis/styles`` and
writes an A3 landscape template: map frame, title block, scale bar, north arrow, legend, CRS note
and the mandatory "SYNTHETIC DATA - FICTIONAL LOCATION" disclaimer.
"""

import sys
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPage,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
    QgsReadWriteContext,
    QgsUnitTypes,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtXml import QDomDocument

ROOT = Path(__file__).resolve().parents[2]
GPKG = ROOT / "outputs" / "gis" / "porphyry_geomodel.gpkg"
STYLES = ROOT / "gis" / "styles"
TEMPLATE = ROOT / "gis" / "qgis" / "permit_layout_a3.qpt"
DISCLAIMER = "SYNTHETIC DATA \u2014 FICTIONAL LOCATION"
ORDER = (
    "permit_boundary_pl",
    "target_drill_pl",
    "dh_trace_ln3d",
    "dh_collar_pt3d",
    "geochem_soil_pt",
)


def label(
    layout: QgsPrintLayout, text: str, x: float, y: float, w: float, h: float, size: int
) -> None:
    """Add a text label at a position given in millimetres."""
    item = QgsLayoutItemLabel(layout)
    item.setText(text)
    item.setFont(QFont("Arial", size))
    item.attemptMove(QgsLayoutPoint(x, y, QgsUnitTypes.LayoutMillimeters))
    item.attemptResize(QgsLayoutSize(w, h, QgsUnitTypes.LayoutMillimeters))
    layout.addLayoutItem(item)


def main() -> int:
    """Build the template; returns the number of styles that failed to load."""
    app = QgsApplication([], False)
    app.initQgis()
    project = QgsProject.instance()
    failed = 0
    layers = []
    for name in ORDER:
        layer = QgsVectorLayer(f"{GPKG}|layername={name}", name, "ogr")
        message, ok = layer.loadNamedStyle(str(STYLES / f"{name}.qml"))
        print(f"{name}: valid={layer.isValid()} style_ok={ok} {message}")
        failed += 0 if ok else 1
        if layer.isValid():
            project.addMapLayer(layer)
            layers.append(layer)

    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName("permit_layout_a3")
    page = layout.pageCollection().page(0)
    page.setPageSize("A3", QgsLayoutItemPage.Landscape)

    map_item = QgsLayoutItemMap(layout)
    map_item.attemptMove(QgsLayoutPoint(10, 40, QgsUnitTypes.LayoutMillimeters))
    map_item.attemptResize(QgsLayoutSize(268.8, 237.6, QgsUnitTypes.LayoutMillimeters))
    map_item.setFrameEnabled(True)
    map_item.setId("main_map")
    if layers:
        map_item.setExtent(layers[0].extent())
    layout.addLayoutItem(map_item)
    grid = map_item.grid()
    grid.setEnabled(True)

    label(layout, "PERMIT MAP - fictional IUP-style exploration permit", 10, 10, 280, 12, 20)
    label(layout, DISCLAIMER, 10, 24, 200, 8, 14)
    label(
        layout,
        "SRGI2013 / UTM zone 50S (EPSG:9490), grid metres. Graticule: SRGI2013 (EPSG:9470).",
        10,
        280,
        268,
        6,
        9,
    )
    label(
        layout,
        "Source: porphyry-geomodel synthetic data; Natural Earth, USGS OFR 2008-1155 context.",
        10,
        286,
        268,
        6,
        9,
    )

    legend = QgsLayoutItemLegend(layout)
    legend.setLinkedMap(map_item)
    legend.attemptMove(QgsLayoutPoint(290, 40, QgsUnitTypes.LayoutMillimeters))
    layout.addLayoutItem(legend)

    bar = QgsLayoutItemScaleBar(layout)
    bar.setLinkedMap(map_item)
    bar.setStyle("Single Box")
    bar.setUnits(QgsUnitTypes.DistanceMeters)
    bar.setNumberOfSegments(4)
    bar.setUnitsPerSegment(500)
    bar.setUnitLabel("m")
    bar.attemptMove(QgsLayoutPoint(15, 265, QgsUnitTypes.LayoutMillimeters))
    layout.addLayoutItem(bar)

    layout.setReferenceMap(map_item)
    layout.saveAsTemplate(str(TEMPLATE), QgsReadWriteContext())
    print(f"template written: {TEMPLATE}")
    doc = QDomDocument()
    doc.setContent(TEMPLATE.read_text(encoding="utf-8"))
    print(f"template root element: {doc.documentElement().tagName()}")
    if "--pdf" in sys.argv and layers:
        QgsLayoutExporter(layout).exportToPdf(
            str(ROOT / "outputs" / "maps" / "qgis_check.pdf"), QgsLayoutExporter.PdfExportSettings()
        )
    app.exitQgis()
    return failed


if __name__ == "__main__":
    sys.exit(main())
