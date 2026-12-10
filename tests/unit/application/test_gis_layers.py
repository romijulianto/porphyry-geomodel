"""LayerData validation and the layer builders (pure application logic)."""

from datetime import date

import numpy as np
import pytest

from porphyry_geomodel.application.gis_layers import (
    drillhole_layers,
    laboratory_code,
    qc_table_layers,
    register_layers,
    surface_layers,
)
from porphyry_geomodel.application.gis_model import (
    LayerData,
    wkt_linestring_z,
    wkt_point,
    wkt_polygon,
)
from porphyry_geomodel.application.gis_ports import ExtractRecord, MagReading
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.curation import Query, QueryStatus
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import desurvey
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Drillhole,
    LithologyInterval,
    SurveyStation,
)
from porphyry_geomodel.domain.grades import DetectionLimits
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType

T = MineGridTransform(10000, 20000, 790000, 9540000, 27.0)


def test_wkt_helpers() -> None:
    assert wkt_point(1, 2) == "POINT (1.0000 2.0000)"
    assert wkt_point(1, 2, 3) == "POINT Z (1.0000 2.0000 3.0000)"
    assert wkt_linestring_z([(0, 0, 1), (1, 1, 2)]).startswith("LINESTRING Z (0.0000 0.0000 1.0000")
    ring = wkt_polygon([(0, 0), (1, 0), (1, 1)])
    assert ring.count("0.0000 0.0000") == 2  # closed automatically


def test_layer_data_checks_lengths_and_crs() -> None:
    with pytest.raises(ValueError, match="differ in length"):
        LayerData("a_b_pt", "Point", 32750, {"x": [1, 2]}, [wkt_point(0, 0)])
    with pytest.raises(ValueError, match="EPSG"):
        LayerData("a_b_pt", "Point", None, {"x": [1]}, [wkt_point(0, 0)])
    with pytest.raises(ValueError, match="agree"):
        LayerData("a_b_tbl", "", None, {"x": [1]}, [wkt_point(0, 0)])
    assert LayerData("a_b_tbl", "", None, {"x": [1, 2, 3]}).n_features == 3


def _hole() -> Drillhole:
    collar = Collar("H1", 10000.0, 20000.0, 1450.0, 50.0)
    surveys = [SurveyStation("H1", 0.0, 90.0, -60.0)]
    assays = [
        Assay("H1", 0.0, 2.0, "S1", 0.1, 0.2, "B1"),
        Assay("H1", 2.0, 4.0, "S2", None, 0.2, "B1"),
    ]
    liths = [LithologyInterval("H1", 0.0, 50.0, "VCL", "LCH")]
    return Drillhole.create(collar, surveys, assays, liths)


def test_drillhole_layers_use_utm_and_elevation() -> None:
    hole = _hole()
    trace = desurvey((10000.0, 20000.0, 1450.0), [0.0], [90.0], [-60.0])
    comp = Composite(
        hole_id="H1",
        from_m=0,
        to_m=4,
        domain="VCL-LCH",
        cu_pct=0.1,
        au_ppm=0.2,
        cu_length=4,
        au_length=4,
        x=10001.0,
        y=20000.0,
        z=1448.0,
    )
    layers = {
        layer.name: layer
        for layer in drillhole_layers([hole], {"H1": trace}, [comp], T, 32750, trace_step_m=10.0)
    }
    collar = layers["dh_collar_pt3d"]
    assert collar.epsg == 32750
    assert collar.geometry_type == "Point Z"  # AC60: collars carry their elevation
    assert collar.geometries == [wkt_point(790000.0, 9540000.0, 450.0)]
    assert collar.vertical_datum is not None
    assert collar.columns["elevation_m"] == [450.0]
    line = layers["dh_trace_ln3d"].geometries
    assert line is not None
    assert line[0].startswith("LINESTRING Z (790000.0000 9540000.0000 450.0000")
    assert layers["dh_composite_pt3d"].geometry_type == "Point Z"
    assert layers["dh_assay_tbl"].columns["cu_pct"] == [0.1, None]
    assert layers["dh_assay_tbl"].epsg is None
    assert np.isfinite(layers["dh_survey_tbl"].columns["dip_deg"][0])  # type: ignore[arg-type]


def test_the_magnetic_layer_is_not_called_reduced_to_the_pole() -> None:
    # WS-B forward-models the induced field at low magnetic latitude: a dipole, never RTP
    mag = [MagReading("L1", "S1", 100.0, 200.0, 50.0, 12.5)]
    layer = next(x for x in surface_layers([], [], mag, T, 9490) if x.name == "geophys_mag_pt")
    assert "RTP" not in layer.title
    assert "low magnetic latitude" in layer.title


def test_assay_layer_carries_detection_limit_unit_and_laboratory() -> None:
    """AC60: the limits are the ones the curation applies, units the domain convention."""
    hole = Drillhole.create(
        Collar("H1", 10000.0, 20000.0, 1450.0, 50.0),
        [SurveyStation("H1", 0.0, 90.0, -60.0)],
        [
            Assay("H1", 0.0, 2.0, "S1", 0.1, 0.2, "B1", certificate_no="LFN-2024-0001"),
            Assay("H1", 2.0, 4.0, "S2", None, 0.2, "B1"),
        ],
        [LithologyInterval("H1", 0.0, 50.0, "VCL", "LCH")],
    )
    trace = desurvey((10000.0, 20000.0, 1450.0), [0.0], [90.0], [-60.0])
    layers = {
        x.name: x
        for x in drillhole_layers(
            [hole], {"H1": trace}, [], T, 32750, detection_limits=DetectionLimits(0.002, 0.01)
        )
    }
    assay = layers["dh_assay_tbl"].columns
    assert assay["cu_dl_pct"] == [0.002, 0.002]
    assert assay["au_dl_ppm"] == [0.01, 0.01]
    assert assay["cu_unit"] == ["pct", "pct"]
    assert assay["au_unit"] == ["ppm", "ppm"]
    assert assay["laboratory"] == ["LFN", None]


def test_laboratory_code_is_the_prefix_of_the_certificate_number() -> None:
    assert laboratory_code("LFN-2024-0001") == "LFN"
    assert laboratory_code("") is None
    assert laboratory_code("-2024") is None


def test_qc_layers_hold_crms_and_inserts_sorted_by_key() -> None:
    db = DrillholeDatabase(
        (),
        (),
        (),
        (),
        qc_samples=(
            QcSample(
                sample_id="S2",
                batch_id="B1",
                qc_type=QcType.BLANK,
                preceding_sample_id="S1",
                cu_pct=0.002,
                au_ppm=0.006,
            ),
            QcSample(
                sample_id="S1",
                batch_id="B1",
                qc_type=QcType.CRM,
                crm_id="CRM-L",
                cu_pct=0.25,
                au_ppm=0.24,
            ),
        ),
        crms=(Crm("CRM-L", 0.25, 0.006, 0.25, 0.012),),
    )
    crm, qc = qc_table_layers(db)
    assert (crm.name, qc.name) == ("dh_crm_tbl", "dh_qc_tbl")
    assert crm.columns["crm_id"] == ["CRM-L"]
    assert qc.columns["sample_id"] == ["S1", "S2"]
    assert qc.columns["qc_type"] == ["crm", "blank"]


def test_register_layers_flatten_the_manifest_into_one_row_per_file() -> None:
    extract = ExtractRecord(
        "EX-1", 1, date(2024, 6, 13), "a" * 64, 16, 2192, 1, {"b.csv": "b" * 64, "a.csv": "c" * 64}
    )
    query = Query(
        "Q1",
        "rule",
        "collar",
        "H1",
        "H1",
        "question",
        "survey",
        QueryStatus.OPEN,
        "kept",
        date(2024, 6, 1),
    )
    queries, extracts, files = register_layers([query], [extract])
    assert (queries.name, extracts.name, files.name) == (
        "dh_query_tbl",
        "dh_extract_tbl",
        "dh_extract_table_tbl",
    )
    assert queries.columns["raised_on"] == ["2024-06-01"]
    assert extracts.columns["extract_name"] == ["EX-1"]
    assert files.columns["table_file"] == ["a.csv", "b.csv"]
    assert files.columns["sha256"] == ["c" * 64, "b" * 64]
