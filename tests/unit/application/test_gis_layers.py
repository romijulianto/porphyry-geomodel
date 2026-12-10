"""LayerData validation and the layer builders (pure application logic)."""

import numpy as np
import pytest

from porphyry_geomodel.application.gis_layers import drillhole_layers, surface_layers
from porphyry_geomodel.application.gis_model import (
    LayerData,
    wkt_linestring_z,
    wkt_point,
    wkt_polygon,
)
from porphyry_geomodel.application.gis_ports import MagReading
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.desurvey import desurvey
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Drillhole,
    LithologyInterval,
    SurveyStation,
)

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
    collar = layers["dh_collar_pt"]
    assert collar.epsg == 32750
    assert collar.geometries == [wkt_point(790000.0, 9540000.0)]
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
