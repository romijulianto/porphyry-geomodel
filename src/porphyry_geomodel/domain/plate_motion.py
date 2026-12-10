"""Horizontal velocity of a site on a rigid plate from an Euler pole: ``v = omega x r``.

The pole is the rotation rate of the plate in a terrestrial reference frame (for example the
ITRF2008 plate motion model), given as Cartesian components in milliarcseconds per year. ``r`` is
the geocentric position of the site on the ellipsoid. The velocity is resolved into east and north
components. A rigid-plate model ignores the deformation inside the plate.
"""

import math
from dataclasses import dataclass

MAS_TO_RAD = math.radians(1.0 / 3_600_000.0)
GRS80_A, GRS80_F = 6378137.0, 1.0 / 298.257222101


@dataclass(frozen=True)
class EulerPole:
    """Cartesian rotation rate of a plate, milliarcseconds per year."""

    wx_mas_per_yr: float
    wy_mas_per_yr: float
    wz_mas_per_yr: float


@dataclass(frozen=True)
class SiteVelocity:
    """East and north velocity of a site, metres per year."""

    east_m_per_yr: float
    north_m_per_yr: float

    @property
    def speed_m_per_yr(self) -> float:
        """Horizontal speed."""
        return math.hypot(self.east_m_per_yr, self.north_m_per_yr)

    @property
    def azimuth_deg(self) -> float:
        """Direction of motion, clockwise from true north."""
        return math.degrees(math.atan2(self.east_m_per_yr, self.north_m_per_yr)) % 360.0


def site_velocity(
    pole: EulerPole,
    lon_deg: float,
    lat_deg: float,
    h_m: float,
    a: float = GRS80_A,
    f: float = GRS80_F,
) -> SiteVelocity:
    """``omega x r`` at a geodetic position, resolved into east and north."""
    lam, phi = math.radians(lon_deg), math.radians(lat_deg)
    e2 = f * (2.0 - f)
    nu = a / math.sqrt(1.0 - e2 * math.sin(phi) ** 2)
    x = (nu + h_m) * math.cos(phi) * math.cos(lam)
    y = (nu + h_m) * math.cos(phi) * math.sin(lam)
    z = (nu * (1.0 - e2) + h_m) * math.sin(phi)
    wx, wy, wz = (
        pole.wx_mas_per_yr * MAS_TO_RAD,
        pole.wy_mas_per_yr * MAS_TO_RAD,
        pole.wz_mas_per_yr * MAS_TO_RAD,
    )
    vx, vy, vz = wy * z - wz * y, wz * x - wx * z, wx * y - wy * x
    east = -math.sin(lam) * vx + math.cos(lam) * vy
    north = (
        -math.sin(phi) * math.cos(lam) * vx
        - math.sin(phi) * math.sin(lam) * vy
        + math.cos(phi) * vz
    )
    return SiteVelocity(east, north)


def displacement_m(v: SiteVelocity, epoch_from: float, epoch_to: float) -> tuple[float, float]:
    """East and north displacement between two epochs (decimal years)."""
    dt = epoch_to - epoch_from
    return v.east_m_per_yr * dt, v.north_m_per_yr * dt
