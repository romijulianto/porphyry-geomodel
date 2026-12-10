"""Overlap table: hectares per category with a fake planar measure (1 m2 = 1e-4 ha)."""

import pytest
from shapely.geometry import Polygon

from porphyry_geomodel.application.analyse_overlaps import (
    AnalyseOverlaps,
    OverlayKind,
    OverlayZone,
    overlay_layers,
)
from porphyry_geomodel.application.overlay_ports import Ring


class PlanarMeasure:
    def area_ha(self, ring: Ring) -> float:
        return Polygon(ring).area / 10_000.0

    def overlap_ha(self, ring: Ring, other: Ring) -> float:
        return Polygon(ring).intersection(Polygon(other)).area / 10_000.0

    def outside_ha(self, ring: Ring, others: list[Ring]) -> float:  # type: ignore[override]
        from shapely.ops import unary_union

        return Polygon(ring).difference(unary_union([Polygon(o) for o in others])).area / 10_000.0


def rect(e0: float, n0: float, e1: float, n1: float) -> tuple[tuple[float, float], ...]:
    return ((e0, n0), (e0, n1), (e1, n1), (e1, n0))


PERMIT = rect(0, 0, 1000, 1000)  # 100 ha


def zones() -> list[OverlayZone]:
    return [
        OverlayZone(OverlayKind.FOREST, "F1", "HPT", "limited", rect(-500, 0, 200, 500),
                    {"ppkh_status": "REQUIRED_NOT_HELD"}),
        OverlayZone(OverlayKind.FOREST, "F2", "HP", "ppkh", rect(200, 0, 400, 500),
                    {"ppkh_status": "APPROVED_SYNTHETIC"}),
        OverlayZone(OverlayKind.SPATIAL_PLAN, "P1", "MIN", "mining", rect(0, 0, 600, 1000)),
        OverlayZone(OverlayKind.NEIGHBOUR, "N1", "IUP_EXP", "neighbour", rect(900, 0, 1500, 1000)),
        OverlayZone(OverlayKind.PARCEL, "L1", "COMMUNITY", "parcel", rect(100, 600, 200, 700),
                    {"holder_type": "community", "source_epsg": "23837"}),
    ]  # fmt: skip


def test_hectares_per_category_and_class() -> None:
    report = AnalyseOverlaps(PlanarMeasure()).execute(PERMIT, zones())
    by = {(r.category, r.code): r for r in report.rows}
    assert report.permit_ha == pytest.approx(100.0)
    assert by[("forest_area", "HPT")].overlap_ha == pytest.approx(10.0)  # 200 x 500 m
    assert by[("forest_area", "HP")].overlap_ha == pytest.approx(10.0)
    assert by[("forest_area", "APL")].overlap_ha == pytest.approx(80.0)  # remainder
    assert by[("spatial_plan", "MIN")].overlap_ha == pytest.approx(60.0)
    assert by[("spatial_plan", "NONE")].overlap_ha == pytest.approx(40.0)
    assert by[("neighbour_permit", "IUP_EXP")].overlap_ha == pytest.approx(10.0)
    assert by[("land_parcel", "COMMUNITY")].overlap_ha == pytest.approx(1.0)
    assert by[("forest_area", "HPT")].pct_of_permit == pytest.approx(10.0)
    assert "PPKH" in by[("forest_area", "HPT")].note
    assert "held" in by[("forest_area", "HP")].note


def test_partition_categories_add_up_to_the_permit() -> None:
    report = AnalyseOverlaps(PlanarMeasure()).execute(PERMIT, zones())
    assert report.total("forest_area") == pytest.approx(100.0)
    assert report.total("spatial_plan") == pytest.approx(100.0)


def test_markdown_table_has_hectares_and_the_synthetic_label() -> None:
    text = AnalyseOverlaps(PlanarMeasure()).execute(PERMIT, zones()).to_markdown()
    assert "Overlap (ha)" in text
    assert "SYNTHETIC" in text
    assert "10.00" in text


def test_layers_have_standard_names_and_the_overlap_table() -> None:
    measure = PlanarMeasure()
    report = AnalyseOverlaps(measure).execute(PERMIT, zones())
    layers = {layer.name: layer for layer in overlay_layers(zones(), report, measure, 9490)}
    assert set(layers) == {
        "land_forest_pl",
        "land_spatialplan_pl",
        "land_neighbourpermit_pl",
        "land_parcel_pl",
        "permit_overlap_tbl",
    }
    forest = layers["land_forest_pl"]
    assert forest.epsg == 9490
    assert list(forest.columns["ppkh_status"]) == ["REQUIRED_NOT_HELD", "APPROVED_SYNTHETIC"]
    assert list(forest.columns["overlap_ha_permit"]) == [10.0, 10.0]
    assert "SYNTHETIC" in forest.title
    table = layers["permit_overlap_tbl"]
    assert table.epsg is None
    assert "overlap_ha" in table.columns


def test_plain_text_table_is_fixed_width_for_the_sheet() -> None:
    text = AnalyseOverlaps(PlanarMeasure()).execute(PERMIT, zones()).to_text()
    lines = text.splitlines()
    assert lines[0].startswith("Overlap with SYNTHETIC overlays")
    assert any("forest_area" in line and "HPT" in line and "10.00" in line for line in lines)
    assert max(len(line) for line in lines) <= 84


def test_protection_forest_prohibits_open_pit_mining_not_all_mining() -> None:
    hl = OverlayZone(OverlayKind.FOREST, "F3", "HL", "protection", rect(400, 0, 600, 500),
                     {"ppkh_status": "OPEN_PIT_PROHIBITED"})  # fmt: skip
    report = AnalyseOverlaps(PlanarMeasure()).execute(PERMIT, [*zones(), hl])
    note = {(r.category, r.code): r for r in report.rows}[("forest_area", "HL")].note
    assert "open-pit mining prohibited" in note
    assert "UU 41/1999 Pasal 38(4)" in note
    assert "underground" in note
    assert "PPKH" in note
    assert "no mining" not in note
