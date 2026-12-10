"""``PyprojGridGeometry``: point scale, meridian convergence and radius of the project CRS."""

import math

from pyproj import CRS, Proj

from porphyry_geomodel.application.geodesy_ports import GridFactors


class PyprojGridGeometry:
    """Adapter implementing the ``GridGeometry`` port with ``Proj.get_factors``."""

    def __init__(self, projected_epsg: int) -> None:
        """Build the projection and read the ellipsoid of the CRS."""
        crs = CRS.from_epsg(projected_epsg)
        self._proj = Proj(crs)
        ellipsoid = crs.ellipsoid
        if ellipsoid is None:
            raise ValueError(f"EPSG:{projected_epsg} has no ellipsoid")
        self._a = float(ellipsoid.semi_major_metre)
        self._e2 = 1.0 - (float(ellipsoid.semi_minor_metre) / self._a) ** 2

    def factors(self, lon: float, lat: float) -> GridFactors:
        """Point scale (meridional), convergence in degrees and the Gaussian mean radius."""
        f = self._proj.get_factors(lon, lat)
        s = math.sin(math.radians(lat))
        w = 1.0 - self._e2 * s * s
        radius = self._a * math.sqrt(1.0 - self._e2) / w  # sqrt(M N) = a sqrt(1 - e2) / w
        return GridFactors(
            scale=float(f.meridional_scale),
            convergence_deg=float(f.meridian_convergence),
            radius_m=radius,
        )
