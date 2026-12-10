"""Transverse Mercator from published formulas, as an independent check of PROJ (spec 004, AC66).

Krueger's series in the form of Karney (2011), "Transverse Mercator with an accuracy of a few
nanometers", J. Geod. 85, 475-485, doi:10.1007/s00190-011-0445-3, eqs. (9)-(13), (24)-(26) and
(35), truncated at the fourth order in the third flattening ``n``. Karney reports that the fourth-
order series is already far below a millimetre within a UTM zone; the test against PROJ measures
the difference instead of assuming it.

This is a second implementation of the same mathematical model PROJ uses (``etmerc``): it checks
the PROJ call (ellipsoid, zone, false origin, axis order) and PROJ's arithmetic, not the datum.
Only the forward projection is coded: the check projects positions that PROJ has inverted, so a
wrong PROJ inverse would show as a difference too.
"""

import math
from dataclasses import dataclass

GRS80 = (6378137.0, 1.0 / 298.257222101)  # (a, f) of GRS 1980
WGS84 = (6378137.0, 1.0 / 298.257223563)  # (a, f) of WGS 84: the ellipsoid EPSG gives SRGI2013


@dataclass(frozen=True)
class TransverseMercator:
    """One transverse Mercator projection on one ellipsoid."""

    a: float
    f: float
    lon0_deg: float
    k0: float
    false_easting: float
    false_northing: float

    @property
    def _n(self) -> float:
        return self.f / (2.0 - self.f)

    @property
    def _e(self) -> float:
        return math.sqrt(self.f * (2.0 - self.f))

    @property
    def _rectifying_radius(self) -> float:
        n = self._n
        return self.a / (1.0 + n) * (1.0 + n**2 / 4.0 + n**4 / 64.0)

    @property
    def _alpha(self) -> tuple[float, float, float, float]:
        n = self._n
        return (
            n / 2.0 - 2.0 * n**2 / 3.0 + 5.0 * n**3 / 16.0 + 41.0 * n**4 / 180.0,
            13.0 * n**2 / 48.0 - 3.0 * n**3 / 5.0 + 557.0 * n**4 / 1440.0,
            61.0 * n**3 / 240.0 - 103.0 * n**4 / 140.0,
            49561.0 * n**4 / 161280.0,
        )

    def _conformal(self, lon_deg: float, lat_deg: float) -> tuple[float, float, float, float]:
        """``tau``, ``tau'``, ``lambda`` and ``phi`` of a point (Karney eqs. 7-9)."""
        phi = math.radians(lat_deg)
        lam = math.radians(lon_deg - self.lon0_deg)
        tau = math.tan(phi)
        e = self._e
        sigma = math.sinh(e * math.atanh(e * tau / math.hypot(1.0, tau)))
        tau_p = tau * math.hypot(1.0, sigma) - sigma * math.hypot(1.0, tau)
        return tau, tau_p, lam, phi

    def _series(self, lon_deg: float, lat_deg: float) -> tuple[float, float, float, float]:
        """``xi``, ``eta`` and the derivatives ``p'``, ``q'`` of the series (eqs. 11, 24-25)."""
        _, tau_p, lam, _ = self._conformal(lon_deg, lat_deg)
        xi_p = math.atan2(tau_p, math.cos(lam))
        eta_p = math.asinh(math.sin(lam) / math.hypot(tau_p, math.cos(lam)))
        xi, eta, p, q = xi_p, eta_p, 1.0, 0.0
        for j, alpha in enumerate(self._alpha, start=1):
            xi += alpha * math.sin(2 * j * xi_p) * math.cosh(2 * j * eta_p)
            eta += alpha * math.cos(2 * j * xi_p) * math.sinh(2 * j * eta_p)
            p += 2 * j * alpha * math.cos(2 * j * xi_p) * math.cosh(2 * j * eta_p)
            q += 2 * j * alpha * math.sin(2 * j * xi_p) * math.sinh(2 * j * eta_p)
        return xi, eta, p, q

    def forward(self, lon_deg: float, lat_deg: float) -> tuple[float, float]:
        """Easting and northing of a geographic position."""
        xi, eta, _, _ = self._series(lon_deg, lat_deg)
        k_a = self.k0 * self._rectifying_radius
        return self.false_easting + k_a * eta, self.false_northing + k_a * xi

    def convergence_deg(self, lon_deg: float, lat_deg: float) -> float:
        """Meridian convergence (Karney eq. 26) with PROJ's sign: dlon * sin(lat) to first order."""
        _, tau_p, lam, _ = self._conformal(lon_deg, lat_deg)
        _, _, p, q = self._series(lon_deg, lat_deg)
        gamma_p = math.atan(tau_p / math.hypot(1.0, tau_p) * math.tan(lam))
        return math.degrees(gamma_p + math.atan2(q, p))

    def point_scale(self, lon_deg: float, lat_deg: float) -> float:
        """Point scale factor (Karney eq. 25)."""
        tau, tau_p, lam, phi = self._conformal(lon_deg, lat_deg)
        _, _, p, q = self._series(lon_deg, lat_deg)
        e = self._e
        k_p = (
            math.sqrt(1.0 - e * e * math.sin(phi) ** 2)
            * math.hypot(1.0, tau)
            / math.hypot(tau_p, math.cos(lam))
        )
        return self.k0 * k_p * self._rectifying_radius / self.a * math.hypot(p, q)


def utm(zone: int, south: bool, ellipsoid: tuple[float, float] = WGS84) -> TransverseMercator:
    """A UTM zone: central meridian ``6 zone - 183``, ``k0 = 0.9996``, 10,000 km N in the south."""
    a, f = ellipsoid
    return TransverseMercator(
        a, f, 6.0 * zone - 183.0, 0.9996, 500000.0, 10_000_000.0 if south else 0.0
    )
