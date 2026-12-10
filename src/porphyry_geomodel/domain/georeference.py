"""Collar position as the surveyor delivers it -> mine grid and reduced level.

The surveyor delivers easting and northing on SRGI2013 / UTM zone 50S (EPSG:9490) and the
ellipsoidal height ``h`` (what GNSS measures). The mine-grid position follows from the fitted
mine-grid transformation, and the reduced level from the orthometric height ``H = h - N`` with
the geoid undulation ``N`` at the collar: ``RL = H + rl_offset``.
"""

from dataclasses import dataclass

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.vertical import ellipsoidal_to_orthometric, orthometric_to_ellipsoidal


@dataclass(frozen=True)
class CollarPosition:
    """A collar on the mine grid, derived from the surveyed fix, and the undulation used."""

    x: float
    y: float
    rl: float
    undulation_m: float


def collar_fix_to_mine(
    easting: float,
    northing: float,
    ellipsoidal_height_m: float,
    undulation_m: float,
    transform: MineGridTransform,
) -> tuple[float, float, float]:
    """Mine-grid ``x``, ``y`` and ``RL`` of a surveyed collar."""
    x, y = transform.from_utm(easting, northing)
    orthometric = ellipsoidal_to_orthometric(ellipsoidal_height_m, undulation_m)
    rl = transform.elevation_to_rl(orthometric)
    return float(x), float(y), float(rl)


def mine_to_collar_fix(
    x: float, y: float, rl: float, undulation_m: float, transform: MineGridTransform
) -> tuple[float, float, float]:
    """Inverse of ``collar_fix_to_mine``: easting, northing and ellipsoidal height."""
    e, n = transform.to_utm(x, y)
    h = orthometric_to_ellipsoidal(float(transform.rl_to_elevation(rl)), undulation_m)
    return float(e), float(n), float(h)
