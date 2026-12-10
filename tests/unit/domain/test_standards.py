"""Layer naming convention (pure rules)."""

import pytest

from porphyry_geomodel.domain.standards import base_geometry, expected_geometry, parse_layer_name


@pytest.mark.parametrize(
    ("name", "theme", "geom", "is_3d"),
    [
        ("dh_collar_pt3d", "dh", "pt", True),
        ("dh_trace_ln3d", "dh", "ln", True),
        ("geochem_soil_pt", "geochem", "pt", False),
        ("permit_boundary_pl", "permit", "pl", False),
        ("dh_assay_tbl", "dh", "tbl", False),
        ("ref_porphyry_deposit_pt", "ref", "pt", False),
    ],
)
def test_valid_names(name: str, theme: str, geom: str, is_3d: bool) -> None:
    parsed = parse_layer_name(name)
    assert parsed is not None
    assert (parsed.theme, parsed.geom, parsed.is_3d) == (theme, geom, is_3d)


@pytest.mark.parametrize(
    "name",
    [
        "Soil",
        "dh_collar",
        "DH_collar_pt",
        "dh-collar-pt",
        "dh_collar_point",
        "dh_x_tbl3d",
        "_a_pt",
        "dh__pt",
    ],
)
def test_invalid_names(name: str) -> None:
    assert parse_layer_name(name) is None


def test_geometry_helpers() -> None:
    assert base_geometry("LineString Z") == ("LineString", True)
    assert base_geometry("MultiPolygon") == ("Polygon", False)
    assert base_geometry("Point") == ("Point", False)
    parsed = parse_layer_name("dh_trace_ln3d")
    assert parsed is not None
    assert expected_geometry(parsed) == ("LineString", True)
