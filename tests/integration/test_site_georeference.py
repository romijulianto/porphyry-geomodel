"""The site georeference against PROJ and the committed EGM2008 crop (spec 004, AC64, AC65)."""

from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.domain.azimuth import NorthReference
from porphyry_geomodel.infrastructure.crs_chain import PyprojCrsChain
from porphyry_geomodel.infrastructure.geoid import ProjGeoid
from porphyry_geomodel.infrastructure.georeference import SiteGeoreference
from porphyry_geomodel.infrastructure.grid_geometry import PyprojGridGeometry
from porphyry_geomodel.interfaces.georeference import build_site_georeference, build_transform
from porphyry_geomodel.interfaces.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = Settings.from_yaml(ROOT / "configs" / "default.yaml")


@pytest.fixture(scope="module")
def site() -> SiteGeoreference:
    return build_site_georeference(SETTINGS)


def test_convergence_is_the_pyproj_value_at_the_reference_point(site: SiteGeoreference) -> None:
    t = build_transform(SETTINGS)
    lon, lat = PyprojCrsChain(9490).utm_to_geographic(np.array([t.utm_e0]), np.array([t.utm_n0]))
    expected = PyprojGridGeometry(9490).factors(float(lon[0]), float(lat[0])).convergence_deg
    assert site.chain.convergence_deg == pytest.approx(expected, abs=1e-12)
    assert site.chain.convergence_deg == pytest.approx(0.0718, abs=1e-4)
    assert site.chain.mine_rotation_deg == pytest.approx(t.rotation_deg)


def test_collar_at_the_reference_point_gets_h_minus_n_plus_1000(site: SiteGeoreference) -> None:
    t = build_transform(SETTINGS)
    n_site = ProjGeoid(ROOT / "data" / "reference" / "proj").undulation(114.93226, -1.98910)
    (p,) = site.collars_to_mine([t.utm_e0], [t.utm_n0], [450.0 + n_site.undulation_m])
    assert (p.x, p.y) == pytest.approx((10000.0, 20000.0), abs=1e-6)
    assert p.undulation_m == pytest.approx(47.667, abs=0.01)
    assert p.rl == pytest.approx(1450.0, abs=0.01)


def test_mine_to_fix_and_back_is_consistent(site: SiteGeoreference) -> None:
    # A consistency check of the code path (forward then inverse), not an accuracy check.
    x, y, rl = [9300.0, 10612.5], [19480.0, 20555.25], [1401.2, 1522.7]
    e, n, h, und = site.mines_to_fix(x, y, rl)
    back = site.collars_to_mine(e, n, h)
    for p, xi, yi, ri, ui in zip(back, x, y, rl, und, strict=True):
        assert (p.x, p.y, p.rl) == pytest.approx((xi, yi, ri), abs=1e-6)
        assert p.undulation_m == pytest.approx(ui, abs=1e-9)


def test_azimuths_pass_through_the_azimuth_chain(site: SiteGeoreference) -> None:
    c = site.chain
    mine = site.azimuth_to_mine(315.0, NorthReference.MAG, 0.286)
    assert mine == pytest.approx(315.0 + 0.286 - c.convergence_deg - c.mine_rotation_deg)
    assert site.mine_to_reference(mine, NorthReference.MAG, 0.286) == pytest.approx(315.0)
