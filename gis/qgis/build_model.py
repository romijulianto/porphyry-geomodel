"""Write the QGIS Processing model ``permit_overlap_ha.model3`` (optional PyQGIS tool).

The model measures how much of the permit each class of one overlay layer covers, in hectares on the
ellipsoid:

1. ``native:intersection``: overlay features cut by the permit polygon, keeping ``code``;
2. ``native:fieldcalculator``: ``overlap_ha = $area / 10000`` (``$area`` is ellipsoidal, on the
   ellipsoid given to the run, see below);
3. ``native:aggregate``: one row per ``code`` with the summed hectares and the fragment count;
4. ``native:dropgeometries``: a plain table, the model output ``overlap_table``.

Run with the Python that ships with QGIS::

    "C:/Program Files/QGIS 4.2.3/bin/python-qgis.bat" gis/qgis/build_model.py

and apply it with ``qgis_process`` (``gis/qgis/README.md`` has the command and the comparison with
the pipeline's ``permit_overlap_tbl``). Pass ``--ellipsoid=EPSG:7030`` (WGS 84, the ellipsoid of the
pipeline's geodesic area) so that ``$area`` is ellipsoidal: without it the area is planar on the
layer CRS.
"""

import sys
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsProcessingModelAlgorithm,
    QgsProcessingModelChildAlgorithm,
    QgsProcessingModelChildParameterSource,
    QgsProcessingModelOutput,
    QgsProcessingModelParameter,
    QgsProcessingParameterFeatureSource,
)
from qgis.PyQt.QtCore import QPointF

OUT = Path(__file__).resolve().parent / "permit_overlap_ha.model3"


def source_param(name: str, description: str) -> QgsProcessingParameterFeatureSource:
    """A polygon input of the model."""
    return QgsProcessingParameterFeatureSource(
        name, description, [Qgis.ProcessingSourceType.VectorPolygon]
    )


def child(
    alg_id: str, child_id: str, description: str, column: int
) -> QgsProcessingModelChildAlgorithm:
    """A model step, placed in a column of the model designer."""
    step = QgsProcessingModelChildAlgorithm(alg_id)
    step.setChildId(child_id)
    step.setDescription(description)
    step.setPosition(QPointF(260.0 * (column + 1), 120.0))
    return step


def from_input(name: str) -> QgsProcessingModelChildParameterSource:
    """A reference to a model input."""
    return QgsProcessingModelChildParameterSource.fromModelParameter(name)


def from_step(child_id: str, output: str = "OUTPUT") -> QgsProcessingModelChildParameterSource:
    """A reference to the output of an earlier step."""
    return QgsProcessingModelChildParameterSource.fromChildOutput(child_id, output)


def static(value: object) -> QgsProcessingModelChildParameterSource:
    """A constant."""
    return QgsProcessingModelChildParameterSource.fromStaticValue(value)


def build() -> QgsProcessingModelAlgorithm:
    """Assemble the four steps."""
    model = QgsProcessingModelAlgorithm("permit_overlap_ha", "porphyry-geomodel")
    model.setName("permit_overlap_ha")
    model.setGroup("porphyry-geomodel")
    for i, (name, text) in enumerate(
        (
            ("PERMIT", "Permit polygon (permit_boundary_pl)"),
            ("OVERLAY", "Overlay polygons with a code field (land_*_pl)"),
        )
    ):
        component = QgsProcessingModelParameter(name)
        component.setPosition(QPointF(20.0, 40.0 + 90.0 * i))
        model.addModelParameter(source_param(name, text), component)

    cut = child("native:intersection", "cut", "Cut the overlay by the permit", 0)
    cut.addParameterSources("INPUT", [from_input("OVERLAY")])
    cut.addParameterSources("OVERLAY", [from_input("PERMIT")])
    cut.addParameterSources("INPUT_FIELDS", [static(["code"])])
    cut.addParameterSources("OVERLAY_FIELDS", [static([])])
    model.addChildAlgorithm(cut)

    area = child("native:fieldcalculator", "area", "Ellipsoidal area in hectares", 1)
    area.addParameterSources("INPUT", [from_step("cut")])
    area.addParameterSources("FIELD_NAME", [static("overlap_ha")])
    area.addParameterSources("FIELD_TYPE", [static(0)])  # decimal number
    area.addParameterSources("FIELD_LENGTH", [static(16)])
    area.addParameterSources("FIELD_PRECISION", [static(6)])
    area.addParameterSources("FORMULA", [static("$area / 10000")])
    model.addChildAlgorithm(area)

    agg = child("native:aggregate", "sum", "Sum per class code", 2)
    agg.addParameterSources("INPUT", [from_step("area")])
    agg.addParameterSources("GROUP_BY", [static('"code"')])
    agg.addParameterSources(
        "AGGREGATES",
        [
            static(
                [
                    {
                        "aggregate": "first_value",
                        "delimiter": ",",
                        "input": '"code"',
                        "length": 20,
                        "name": "code",
                        "precision": 0,
                        "sub_type": 0,
                        "type": 10,
                        "type_name": "text",
                    },
                    {
                        "aggregate": "sum",
                        "delimiter": ",",
                        "input": '"overlap_ha"',
                        "length": 16,
                        "name": "overlap_ha",
                        "precision": 6,
                        "sub_type": 0,
                        "type": 6,
                        "type_name": "double precision",
                    },
                    {
                        "aggregate": "count",
                        "delimiter": ",",
                        "input": '"code"',
                        "length": 10,
                        "name": "n_fragments",
                        "precision": 0,
                        "sub_type": 0,
                        "type": 2,
                        "type_name": "integer",
                    },
                ]
            )
        ],
    )
    model.addChildAlgorithm(agg)

    table = child("native:dropgeometries", "table", "Plain table", 3)
    table.addParameterSources("INPUT", [from_step("sum")])
    out = QgsProcessingModelOutput("overlap_table", "Overlap table")
    out.setChildId("table")
    out.setChildOutputName("OUTPUT")
    out.setDescription("Overlap table")
    table.setModelOutputs({"overlap_table": out})
    model.addChildAlgorithm(table)
    return model


def main() -> int:
    """Write the model file; return a process exit code."""
    app = QgsApplication([], False)
    app.initQgis()
    try:
        # the native algorithms must be registered for the model to validate
        from qgis.analysis import QgsNativeAlgorithms

        QgsApplication.processingRegistry().addProvider(QgsNativeAlgorithms())
        model = build()
        if not model.toFile(str(OUT)):
            print(f"could not write {OUT}")
            return 1
        print(f"model written: {OUT}")
        valid, problems = model.validate()
        print("validation:", "ok" if valid else problems)
        return 0 if valid else 1
    finally:
        app.exitQgis()


if __name__ == "__main__":
    sys.exit(main())
