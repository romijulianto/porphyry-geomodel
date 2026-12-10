"""The fictional prospect must sit on land, far from any coast (regression guard).

An earlier reference point (UTM 50S 520000 / 9830000) was described as inland but lies in the
Makassar Strait. Every committed configuration is checked: the whole footprint (permit polygon
and collars) plus a 25 km buffer must be inside a Natural Earth land polygon. A simplified land
extract of Borneo and Sulawesi is committed in ``tests/data`` so the check runs everywhere; when
the full Natural Earth file is present in ``data/external`` it is checked too.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely
from pyproj import Transformer
from shapely.geometry import MultiPoint, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry

from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
CONFIGS = sorted((ROOT / "configs").glob("*.yaml"))
LAND_EXTRACT = ROOT / "tests" / "data" / "land_borneo_sulawesi.geojson"
NATURAL_EARTH = ROOT / "data" / "external" / "ne_50m_admin_0_countries.zip"
BUFFER_M = 25_000.0
UTM_50S = 9490
# Capital area (IKN/Nusantara), Balikpapan and Samarinda: the prospect keeps well away from them.
KEEP_AWAY_KM = 30.0
CITIES_LONLAT = {"IKN": (116.7, -0.97), "Balikpapan": (116.83, -1.27), "Samarinda": (117.15, -0.50)}
OLD_REFERENCE_UTM = (520000.0, 9830000.0)  # in the Makassar Strait: must never come back


def _to_utm(geom: BaseGeometry) -> BaseGeometry:
    t = Transformer.from_crs(4326, UTM_50S, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def _land_extract() -> BaseGeometry:
    fc = json.loads(LAND_EXTRACT.read_text(encoding="utf-8"))
    return _to_utm(shape(fc["features"][0]["geometry"]))


def _land_natural_earth() -> BaseGeometry:
    import geopandas as gpd

    countries = gpd.read_file(f"zip://{NATURAL_EARTH}")
    return _to_utm(
        shapely.union_all(list(countries.geometry)).intersection(shapely.box(108, -8, 123, 8))
    )


LAND_SOURCES = {
    "committed extract": _land_extract,
    "natural earth": _land_natural_earth,
}


def _land(name: str) -> BaseGeometry:
    if name == "natural earth" and not NATURAL_EARTH.exists():
        pytest.skip("data/external/ne_50m_admin_0_countries.zip not downloaded (pgm external)")
    return LAND_SOURCES[name]()


def footprint(settings: Settings) -> BaseGeometry:
    """Permit polygon plus the raw collars in UTM, as one convex footprint."""
    transform = gc.build_transform(settings)
    permit = gc.build_permit(settings).execute()
    pts = [(e, n) for e, n in permit.outline_utm]
    collars = pd.read_csv(ROOT / "data" / "raw" / "collar.csv")
    e, n = transform.to_utm(collars["x_mine"].to_numpy(), collars["y_mine"].to_numpy())
    pts += list(zip(e.tolist(), n.tolist(), strict=True))
    return MultiPoint(pts).convex_hull


def _footprint_on_land(footprint_utm: BaseGeometry, land: BaseGeometry) -> bool:
    return bool(land.contains(footprint_utm.buffer(BUFFER_M)))


@pytest.mark.parametrize("source", list(LAND_SOURCES))
@pytest.mark.parametrize("config", CONFIGS, ids=lambda p: p.name)
def test_prospect_footprint_and_buffer_are_on_land(config: Path, source: str) -> None:
    settings = Settings.from_yaml(config)
    assert settings.gis.crs.utm_epsg == UTM_50S
    assert _footprint_on_land(footprint(settings), _land(source))


def test_prospect_is_far_from_the_capital_area_and_east_coast_cities() -> None:
    settings = Settings.from_yaml(ROOT / "configs" / "default.yaml")
    fp = footprint(settings)
    for name, (lon, lat) in CITIES_LONLAT.items():
        city = _to_utm(Point(lon, lat))
        assert fp.distance(city) / 1000.0 >= KEEP_AWAY_KM, name


def test_the_check_rejects_the_old_marine_reference_point() -> None:
    old = Polygon(
        [
            (OLD_REFERENCE_UTM[0] + dx, OLD_REFERENCE_UTM[1] + dy)
            for dx, dy in [(-1150, -950), (1150, -950), (1150, 950), (-1150, 950)]
        ]
    )
    assert not _footprint_on_land(old, _land("committed extract"))
