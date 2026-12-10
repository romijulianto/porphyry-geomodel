"""AC41: synthetic overlays, overlap hectares, TM-3 parcels on the project grid, GeoPackage layers."""

import pyogrio
import pytest
from shapely.geometry import Polygon

from porphyry_geomodel.application.analyse_overlaps import overlay_layers
from porphyry_geomodel.application.build_permit import permit_layers
from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
from porphyry_geomodel.infrastructure.overlay_measure import ShapelyOverlayMeasure
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace


def test_parcels_land_inside_the_permit_after_reprojection(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    permit = Polygon(gc.build_permit(s).execute().outline_utm)
    parcels = [z for z in gc.build_overlay_zones(s) if z.kind.value == "land_parcel"]
    assert len(parcels) == 6
    inside = [Polygon(z.ring).intersects(permit) for z in parcels]
    assert sum(inside) >= 4  # most parcels sit in or against the permit by design
    assert all(z.attributes["source_epsg"] == "23837" for z in parcels)


def test_overlap_table_covers_every_category_and_partitions_add_up(
    gis_workspace: GisWorkspace,
) -> None:
    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    _, report = gc.analyse_overlaps(s, permit)
    cats = {r.category for r in report.rows}
    assert cats == {"forest_area", "spatial_plan", "neighbour_permit", "land_parcel"}
    assert report.total("forest_area") == pytest.approx(report.permit_ha, rel=1e-6)
    assert report.total("spatial_plan") == pytest.approx(report.permit_ha, rel=1e-6)
    forest = {r.code: r for r in report.rows if r.category == "forest_area"}
    assert forest["HPT"].status == "REQUIRED_NOT_HELD"
    assert forest["HP"].overlap_ha > 0.0  # the borrow-use case touches the permit
    assert forest["HL"].overlap_ha > 0.0  # protection forest: a no-go corner of the permit
    assert report.permit_ha == pytest.approx(permit.area_geodesic_ha, rel=1e-9)


def test_overlay_layers_are_published_and_pass_the_standards(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    zones, report = gc.analyse_overlaps(s, permit)
    measure = ShapelyOverlayMeasure(gc.build_crs_chain(s), PyprojGeodesicArea())
    layers = permit_layers(permit, s.gis.crs.utm_epsg) + overlay_layers(
        zones, report, measure, s.gis.crs.utm_epsg
    )
    gc.build_publisher(s).publish(layers)
    names = set(pyogrio.list_layers(gc.gpkg_path(s))[:, 0])
    assert {"land_forest_pl", "land_spatialplan_pl", "land_neighbourpermit_pl"} <= names
    assert {"land_parcel_pl", "permit_overlap_tbl"} <= names
    result = gc.build_standards_check().execute(gc.gpkg_path(s))
    assert result.passed, [str(v) for v in result.violations]


def test_zones_of_one_kind_do_not_overlap(gis_workspace: GisWorkspace) -> None:
    zones = gc.build_overlay_zones(gis_workspace.settings)
    for kind in {z.kind for z in zones}:
        polys = [(z.zone_id, Polygon(z.ring)) for z in zones if z.kind is kind]
        for i, (ida, a) in enumerate(polys):
            for idb, b in polys[i + 1 :]:
                assert a.intersection(b).area < 1.0, (ida, idb)
