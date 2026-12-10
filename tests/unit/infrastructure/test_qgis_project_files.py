"""AC77/AC78: the committed QGIS project and Processing model, checked without QGIS.

A ``.qgz`` is a zip holding XML and a ``.model3`` is XML, so the standard library can open both.
The files are built by ``gis/qgis/build_project.py`` and ``gis/qgis/build_model.py`` with the
locally installed QGIS (see ``gis/qgis/README.md``); nothing here needs QGIS.
"""

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from porphyry_geomodel.domain.standards import parse_layer_name
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository

QGIS_DIR = Path(__file__).resolve().parents[3] / "gis" / "qgis"
PROJECT = QGIS_DIR / "porphyry_geomodel.qgz"
MODEL = QGIS_DIR / "permit_overlap_ha.model3"
GPKG_SOURCE = "../../outputs/gis/porphyry_geomodel.gpkg"
EXPECTED_LAYERS = {
    "permit_boundary_pl",
    "permit_vertex_pt",
    "land_forest_pl",
    "land_spatialplan_pl",
    "land_neighbourpermit_pl",
    "land_parcel_pl",
    "geol_stock_footprint_pl",
    "geol_stock_contour_ln",
    "dh_collar_pt3d",
    "dh_trace_ln3d",
    "dh_composite_pt3d",
    "geochem_soil_pt",
    "geochem_rockchip_pt",
    "target_drill_pl",
}
COMMON_ITEMS = {"title", "main_map", "legend", "scale_bar", "north_arrow", "disclaimer"}
ABSOLUTE_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]")


@pytest.fixture(scope="module")
def project() -> ET.Element:
    with zipfile.ZipFile(PROJECT) as z:
        name = next(n for n in z.namelist() if n.endswith(".qgs"))
        return ET.fromstring(z.read(name))


def _layers(project: ET.Element) -> dict[str, str]:
    """``{layer name: datasource}``."""
    return {
        m.findtext("layername", ""): m.findtext("datasource", "") for m in project.iter("maplayer")
    }


def test_the_project_reads_the_geopackage_layers_by_relative_path(project: ET.Element) -> None:
    layers = _layers(project)
    vectors = {k: v for k, v in layers.items() if "|layername=" in v}
    assert set(vectors) == EXPECTED_LAYERS
    for name, source in vectors.items():
        assert source == f"{GPKG_SOURCE}|layername={name}", name
    assert layers["target_prospectivity"] == "../../outputs/gis/target_prospectivity.tif"


def test_every_layer_follows_the_naming_convention_of_the_data_standards(
    project: ET.Element,
) -> None:
    themes = CodeListRepository().load().themes
    for name in EXPECTED_LAYERS:
        parsed = parse_layer_name(name)
        assert parsed is not None, name
        assert parsed.theme in themes, name


def test_no_absolute_path_and_no_account_name_is_committed(project: ET.Element) -> None:
    with zipfile.ZipFile(PROJECT) as z:
        text = "".join(
            z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".qgs")
        )
    assert not ABSOLUTE_PATH.findall(text)
    assert project.get("saveUser") == ""
    assert project.get("saveUserFull") == ""


def test_the_project_crs_is_srgi2013_utm_50s(project: ET.Element) -> None:
    assert project.findtext("projectCrs/spatialrefsys/authid") == "EPSG:9490"
    assert (
        project.find("properties/Paths") is None
        or project.findtext("properties/Paths/Absolute") != "true"
    )


def _layout(project: ET.Element, name: str) -> ET.Element:
    return next(layout for layout in project.iter("Layout") if layout.get("name") == name)


def _item_ids(layout: ET.Element) -> set[str]:
    return {i.get("id", "") for i in layout.findall("LayoutItem")}


def test_the_permit_layout_is_a3_landscape_with_its_furniture_and_a_coordinate_grid(
    project: ET.Element,
) -> None:
    layout = _layout(project, "permit_a3")
    assert _item_ids(layout) >= COMMON_ITEMS
    page = layout.find("PageCollection/LayoutItem")
    assert page is not None
    assert page.get("size") == "420,297,mm"
    main_map = next(i for i in layout.findall("LayoutItem") if i.get("id") == "main_map")
    grid = main_map.find("ComposerMapGrid")
    assert grid is not None
    assert grid.get("intervalX") == "500"
    assert grid.findtext("spatialrefsys/authid") == "EPSG:9490"
    # the permit corner table is an attribute-table multiframe with one frame
    frames = {f.get("id") for f in layout.iter("LayoutItem") if f.get("type") == "65647"}
    assert "vertex_table" in frames
    assert any(m.get("type") == "65649" for m in layout.findall("LayoutMultiFrame"))


def test_the_atlas_has_one_page_per_target_with_the_target_layer_as_coverage(
    project: ET.Element,
) -> None:
    layout = _layout(project, "target_atlas_a3")
    assert _item_ids(layout) >= COMMON_ITEMS
    atlas = layout.find("Atlas")
    assert atlas is not None
    assert atlas.get("enabled") == "1"
    coverage = next(
        m for m in project.iter("maplayer") if m.findtext("id") == atlas.get("coverageLayer")
    )
    assert coverage.findtext("layername") == "target_drill_pl"
    assert atlas.get("sortKey") == '"rank"'
    main_map = next(i for i in layout.findall("LayoutItem") if i.get("id") == "main_map")
    assert main_map.find("AtlasMap").get("atlasDriven") == "1"  # type: ignore[union-attr]


def test_the_two_map_themes_exist(project: ET.Element) -> None:
    names = {t.get("name") for t in project.iter("visibility-preset")}
    assert {"permit_overview", "target_atlas"} <= names


def test_the_processing_model_chains_intersection_area_aggregate_and_a_table() -> None:
    root = ET.parse(MODEL).getroot()
    steps = {}
    for child in root.findall("Option[@name='children']/Option"):
        alg = child.find("Option[@name='alg_id']")
        assert alg is not None
        steps[child.get("name")] = alg.get("value")
    assert steps == {
        "cut": "native:intersection",
        "area": "native:fieldcalculator",
        "sum": "native:aggregate",
        "table": "native:dropgeometries",
    }
    text = MODEL.read_text(encoding="utf-8")
    assert "$area / 10000" in text
    assert "overlap_table" in text
    assert not ABSOLUTE_PATH.findall(text)


def test_the_protection_forest_class_says_open_pit_mining_is_prohibited(
    project: ET.Element,
) -> None:
    """Spec 004 AC68: the protection-forest rule prohibits open-pit mining, not all mining."""
    forest = next(
        m for m in project.iter("maplayer") if m.findtext("layername", "") == "land_forest_pl"
    )
    labels = {c.get("value"): c.get("label", "") for c in forest.iter("category")}
    assert "open-pit mining prohibited" in labels["HL"]
    assert "no mining" not in " ".join(labels.values())


def test_the_overlap_comparison_is_within_tolerance_and_names_the_forest_rule() -> None:
    """AC78 with AC68: the committed comparison carries the pipeline's permit status per class."""
    text = (QGIS_DIR / "overlap_comparison.md").read_text(encoding="utf-8")
    assert "| category | class | status | pipeline (ha) | QGIS (ha) | difference (ha) |" in text
    hl = next(line for line in text.splitlines() if line.startswith("| forest_area | HL |"))
    assert "| OPEN_PIT_PROHIBITED |" in hl
    assert "NOT_PERMITTED" not in text
    assert "(within the 0.01 ha tolerance)" in text
