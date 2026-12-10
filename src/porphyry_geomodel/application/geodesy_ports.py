"""Ports of the geodesy report: grid geometry, geoid, datum catalogue (``typing.Protocol``)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from porphyry_geomodel.domain.azimuth import NorthReference
from porphyry_geomodel.domain.georeference import CollarPosition


@dataclass(frozen=True)
class GridFactors:
    """Projection properties at one point: point scale, meridian convergence, mean radius."""

    scale: float
    convergence_deg: float  # grid north minus true north, positive east (pyproj convention)
    radius_m: float  # Gaussian mean radius of the ellipsoid at the latitude


class GridGeometry(Protocol):
    """Scale factor and convergence of the project projected CRS."""

    def factors(self, lon: float, lat: float) -> GridFactors:
        """Factors at a geographic position."""
        ...


@dataclass(frozen=True)
class GeoidValue:
    """Geoid separation ``N = h - H`` at a point and where it came from."""

    model: str
    vertical_epsg: int
    undulation_m: float
    accuracy_m: float | None
    source: str


class GeoidModel(Protocol):
    """A geoid model evaluated through the projection library."""

    def undulation(self, lon: float, lat: float) -> GeoidValue:
        """Geoid undulation at a geographic position."""
        ...


@dataclass(frozen=True)
class CrsIdentity:
    """A CRS looked up in the EPSG database: code and registered name."""

    epsg: int
    name: str


@dataclass(frozen=True)
class HorizontalDatumInfo:
    """The project horizontal datum and its EPSG codes, read from the CRS database."""

    geographic_2d: CrsIdentity
    geographic_3d: CrsIdentity
    geocentric: CrsIdentity
    projected: CrsIdentity
    compound: CrsIdentity | None  # SRGI2013 + INAGeoid2020 (the national compound CRS)
    reference_epoch: float | None  # frame reference epoch of the datum (SRGI2013: 2012.0)


@dataclass(frozen=True)
class OperationStep:
    """One step of a PROJ operation route; ``is_null`` when all its parameters are zero."""

    name: str
    method: str
    accuracy_m: float | None
    is_null: bool


@dataclass(frozen=True)
class Wgs84Difference:
    """SRGI2013 minus WGS 84 at the site, through the named EPSG operation and its steps."""

    operation: str
    accuracy_m: float | None
    d_easting_m: float
    d_northing_m: float
    steps: tuple[OperationStep, ...] = ()

    @property
    def horizontal_m(self) -> float:
        """Length of the horizontal difference."""
        return math.hypot(self.d_easting_m, self.d_northing_m)


@dataclass(frozen=True)
class LegacyCase:
    """One legacy datum relevant to the site, its operation to SRGI2013 and its limits."""

    key: str
    role: str
    geographic: CrsIdentity
    projected: CrsIdentity
    operation: str
    authority_code: str
    accuracy_m: float | None  # stated by the EPSG record; ``None`` when the record gives none
    area_of_use: str
    site_in_area_bbox: bool
    shift_m: float  # misplacement if the legacy numbers were read as SRGI2013 UTM
    point_scale_at_site: float  # projection scale of the legacy projected CRS at the site
    caveat: str


class DatumCatalogue(Protocol):
    """Looks up the horizontal datum, the WGS 84 difference and the legacy datums."""

    def horizontal_datum(self) -> HorizontalDatumInfo:
        """EPSG identities of SRGI2013 as configured."""
        ...

    def wgs84_difference(self, lon: float, lat: float) -> Wgs84Difference:
        """SRGI2013 UTM minus WGS 84 UTM at a point (static operation, no epoch)."""
        ...

    def legacy_cases(self, lon: float, lat: float) -> list[LegacyCase]:
        """The legacy datums of the configuration evaluated at the site."""
        ...


class RawGeoreference(Protocol):
    """Converts what the surveyor and the survey contractor deliver to the mine grid (AC64, AC65).

    Collars arrive on the project CRS (SRGI2013 / UTM 50S) with ellipsoidal heights; downhole
    readings arrive in the north reference of their instrument.
    """

    def collars_to_mine(
        self,
        easting: Sequence[float],
        northing: Sequence[float],
        ellipsoidal_height_m: Sequence[float],
    ) -> list[CollarPosition]:
        """Mine-grid position, reduced level and the geoid undulation used, per collar."""
        ...

    def azimuth_to_mine(
        self, reading_deg: float, north_ref: NorthReference, declination_deg: float | None
    ) -> float:
        """A reading in its own north reference as a mine-grid azimuth."""
        ...
