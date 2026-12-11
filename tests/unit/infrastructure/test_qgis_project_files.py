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
from porphyry_geomodel.infrastructure.maps.sheet import GRID_INTERVAL_M, STANDARD_SCALES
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
    "bm_pit_shell_pl",
}
COMMON_ITEMS = {"title", "main_map", "legend", "scale_bar", "north_arrow", "disclaimer"}
#: AC100f/AC102b: the title block and the north diagram carried by both layouts.
TITLE_BLOCK_ITEMS = {
    "title_block",
    "tb_project",
    "tb_sheet",
    "tb_scale",
    "tb_crs",
    "tb_source",
    "tb_date",
}
DIAGRAM_ITEMS = {"orientation_tn", "orientation_gn", "orientation_mn", "orientation_note"}
FONT = "DejaVu Sans"
RETIRED_TERMS = ("borrow-use", "borrow use", "ippkh", "pinjam pakai")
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


def _all_text(project: ET.Element) -> str:
    return ET.tostring(project, encoding="unicode")


def test_the_permit_layout_is_drawn_at_a_standard_scale(project: ET.Element) -> None:
    """AC100a/AC102b: no 1:10,695: the extent spans a standard denominator times the item width."""
    layout = _layout(project, "permit_a3")
    main_map = next(i for i in layout.findall("LayoutItem") if i.get("id") == "main_map")
    extent = main_map.find("Extent")
    assert extent is not None
    width_m = float(extent.get("xmax", "0")) - float(extent.get("xmin", "0"))
    height_m = float(extent.get("ymax", "0")) - float(extent.get("ymin", "0"))
    width_mm, height_mm = (float(v) for v in main_map.get("size", "").split(",")[:2])
    for span_m, span_mm in ((width_m, width_mm), (height_m, height_mm)):
        denominator = span_m / (span_mm / 1000.0)
        assert min(abs(denominator / s - 1.0) for s in STANDARD_SCALES) < 1e-3, denominator


def test_the_atlas_steps_through_predefined_standard_scales(project: ET.Element) -> None:
    layout = _layout(project, "target_atlas_a3")
    main_map = next(i for i in layout.findall("LayoutItem") if i.get("id") == "main_map")
    atlas_map = main_map.find("AtlasMap")
    assert atlas_map is not None
    assert atlas_map.get("scalingMode") == "1"  # predefined
    scales = [float(e.get("Value", "0")) for e in project.iter("Scale")]
    assert project.find("ProjectViewSettings").get("UseProjectScales") == "1"  # type: ignore[union-attr]
    assert set(STANDARD_SCALES) <= {round(s) for s in scales}


@pytest.mark.parametrize("name", ["permit_a3", "target_atlas_a3"])
def test_each_layout_has_a_utm_grid_and_a_dms_graticule(project: ET.Element, name: str) -> None:
    main_map = next(
        i for i in _layout(project, name).findall("LayoutItem") if i.get("id") == "main_map"
    )
    grids = {g.get("name"): g for g in main_map.iter("ComposerMapGrid")}
    assert set(grids) == {"utm_grid", "geo_grid"}
    assert grids["utm_grid"].findtext("spatialrefsys/authid") == "EPSG:9490"
    geo = grids["geo_grid"]
    assert geo.findtext("spatialrefsys/authid") == "EPSG:9470"  # SRGI2013 geographic
    assert geo.get("annotationFormat") == "2"  # degrees, minutes, seconds
    assert geo.get("showAnnotation") == "1"


@pytest.mark.parametrize("name", ["permit_a3", "target_atlas_a3"])
def test_each_layout_has_a_title_block_and_a_north_diagram(project: ET.Element, name: str) -> None:
    ids = _item_ids(_layout(project, name))
    assert ids >= TITLE_BLOCK_ITEMS
    assert ids >= DIAGRAM_ITEMS


def test_the_title_block_states_scale_crs_source_and_the_disclaimer(project: ET.Element) -> None:
    layout = _layout(project, "permit_a3")
    texts = {
        i.get("id"): i.get("labelText", "")
        for i in layout.findall("LayoutItem")
        if i.get("id", "").startswith("tb_") or i.get("id") == "disclaimer"
    }
    assert "map_scale" in texts["tb_scale"]
    for needle in ("EPSG:9490", "Transverse Mercator", "central meridian 117", "EPSG:9470"):
        assert needle in texts["tb_crs"], needle
    assert "synthetic" in texts["tb_source"].lower()
    assert "SYNTHETIC DATA" in texts["disclaimer"]
    assert "FICTIONAL LOCATION" in texts["disclaimer"]


def test_every_text_format_names_the_same_font_family(project: ET.Element) -> None:
    """AC100c: DejaVu Sans is set explicitly everywhere (layout labels, grids, tables, labelling)."""
    families = {e.get("fontFamily") for e in project.iter("text-style")}
    assert families == {FONT}, families


def test_the_forest_legend_says_ppkh_and_no_retired_term_remains(project: ET.Element) -> None:
    text = _all_text(project)
    for term in RETIRED_TERMS:
        assert term not in text.lower(), term
    forest = next(
        m for m in project.iter("maplayer") if m.findtext("layername", "") == "land_forest_pl"
    )
    labels = {c.get("value"): c.get("label", "") for c in forest.iter("category")}
    assert "PPKH" in labels["HPT"]
    assert "PPKH" in labels["HP"]
    assert "Persetujuan Penggunaan Kawasan Hutan" in text  # spelled out once in the legend


@pytest.mark.parametrize("pdf", ["permit_a3.pdf", "target_atlas_a3.pdf"])
def test_the_committed_qgis_pdfs_embed_the_font_as_truetype(pdf: str) -> None:
    data = (QGIS_DIR / "renders" / pdf).read_bytes().decode("latin-1")
    fonts = set(re.findall(r"/BaseFont\s*/(?:[A-Z]{6}\+)?([A-Za-z0-9-]+)", data))
    assert fonts
    assert all(f.startswith("DejaVuSans") for f in fonts), fonts
    assert "/FontFile2" in data
    assert "/Type3" not in data
    box = re.search(r"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", data)
    assert box is not None
    assert (round(float(box.group(1))), round(float(box.group(2)))) == (1191, 842)  # A3 landscape


def test_the_qgis_script_and_the_matplotlib_sheets_use_the_same_scales_and_grid_spacing() -> None:
    """The script cannot import the package (it runs in the QGIS Python), so compare the source."""
    import ast

    tree = ast.parse((QGIS_DIR / "build_project.py").read_text(encoding="utf-8"))
    values = {
        t.id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        for t in node.targets
        if isinstance(t, ast.Name) and t.id in {"STANDARD_SCALES", "GRID_INTERVAL_M"}
    }
    assert values["STANDARD_SCALES"] == STANDARD_SCALES
    assert values["GRID_INTERVAL_M"] == GRID_INTERVAL_M


def test_the_permit_theme_draws_both_pit_shells(project: ET.Element) -> None:
    """Spec 005 AC86 in QGIS: the unconstrained and the constrained shell on the permit layout."""
    shells = next(
        m for m in project.iter("maplayer") if m.findtext("layername", "") == "bm_pit_shell_pl"
    )
    labels = {c.get("value"): c.get("label", "") for c in shells.iter("category")}
    assert set(labels) == {"UNCONSTRAINED", "CONSTRAINED"}
    assert all("illustrative" in label for label in labels.values())
    layer_id = shells.findtext("id", "")
    preset = next(
        t for t in project.iter("visibility-preset") if t.get("name") == "permit_overview"
    )
    visible = {e.get("id") for e in preset.iter("layer") if e.get("visible") == "1"}
    assert layer_id in visible
