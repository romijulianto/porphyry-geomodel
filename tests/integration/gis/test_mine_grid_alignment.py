"""The pit shell and the mine-grid deliverables use the same constraint polygons (spec 005).

Workstream A rasterises the permit, protection forest, river buffer and neighbouring IUP on the
pit grid (ADR-0027); workstream B exports the same layers in the mine grid (ADR-0029). Both bring
the UTM rings into the mine grid through one function, ``domain.constraint_layers.
ring_to_mine_grid``, and this test checks that the polygons that constrain the shell are the
polygons a mine geologist receives.
"""

from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon

from porphyry_geomodel.application.analyse_overlaps import overlay_layers
from porphyry_geomodel.application.build_permit import permit_layers
from porphyry_geomodel.domain.constraint_layers import ring_to_mine_grid, to_mine_grid
from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
from porphyry_geomodel.infrastructure.geopackage import GeoPackagePublisher
from porphyry_geomodel.infrastructure.interop.constraints import GeoPackageConstraintSource
from porphyry_geomodel.infrastructure.overlay_measure import ShapelyOverlayMeasure
from porphyry_geomodel.infrastructure.pit_shells import ring_to_mine, zone_to_mine
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.georeference import build_transform
from porphyry_geomodel.interfaces.pit_container import ALL_CONSTRAINTS, constraint_zones
from tests.integration.gis.conftest import GisWorkspace

#: pit constraint key -> exported layer name
LAYER_OF = {
    "permit": "PERMIT",
    "protection_forest": "FOREST",
    "river_buffer": "RIVER_BUFFER",
    "neighbour_permit": "NEIGHBOUR_IUP",
}
#: the GeoPackage stores coordinates to 0.1 mm (``gis_model.wkt_polygon``): a vertex read back is
#: within 0.05 mm of the ring that constrains the shell in each axis
TOLERANCE_M = 1e-4


def _flat(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.zeros_like(x)


def test_pit_constraints_are_the_exported_constraint_layers(
    gis_workspace: GisWorkspace, tmp_path: Path
) -> None:
    s = gis_workspace.settings
    transform = build_transform(s)
    # the permit and overlay layers as ``pgm maps`` publishes them, in a GeoPackage of this test
    permit = gc.build_permit(s).execute()
    zones, overlaps = gc.analyse_overlaps(s, permit)
    measure = ShapelyOverlayMeasure(gc.build_crs_chain(s), PyprojGeodesicArea())
    utm = s.gis.crs.utm_epsg
    gpkg = tmp_path / "constraints.gpkg"
    GeoPackagePublisher(gpkg, None).publish(
        [*permit_layers(permit, utm), *overlay_layers(zones, overlaps, measure, utm)]
    )
    source = GeoPackageConstraintSource(gpkg, s.gis.mine_grid.river_buffer_codes)
    exported = {layer.name: layer for layer in to_mine_grid(source.load(), transform, _flat)}
    constraints = constraint_zones(s, ALL_CONSTRAINTS)
    assert [z.key for z in constraints] == list(LAYER_OF)
    for zone in constraints:
        polygons = [Polygon(f.xyz[:, :2]) for f in exported[LAYER_OF[zone.key]].features]
        assert zone.rings, zone.key
        for ring in zone.rings:
            # every ring that limits the shell is one exported feature, vertex for vertex
            pit = ring_to_mine(ring, transform)
            match = [p for p in polygons if shapely.hausdorff_distance(p, pit) < TOLERANCE_M]
            assert len(match) == 1, zone.key
            assert len(match[0].exterior.coords) == len(pit.exterior.coords), zone.key
        if zone.key != "protection_forest":  # the forest layer also holds zones that allow a pit
            union = shapely.union_all(polygons)
            assert shapely.hausdorff_distance(zone_to_mine(zone, transform), union) < TOLERANCE_M


def test_one_function_takes_a_ring_into_the_mine_grid(gis_workspace: GisWorkspace) -> None:
    transform = build_transform(gis_workspace.settings)
    ring = [(transform.utm_e0 + dx, transform.utm_n0 + dy) for dx, dy in [(0, 0), (90, 0), (0, 60)]]
    xy = ring_to_mine_grid(np.asarray(ring), transform)
    assert np.array_equal(np.asarray(ring_to_mine(ring, transform).exterior.coords)[:-1], xy)
