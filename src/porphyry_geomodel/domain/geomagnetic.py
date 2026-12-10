"""Reference geomagnetic field at a date, and the field a downhole magnetic tool sees.

The reference is one model query (for example WMM-2025 at the site) with its secular variation:
``value(t) = value(t0) + rate * (t - t0)``, years of 365.25 days. Angles in degrees, field in nT.
``x`` north, ``y`` east, ``z`` down (the geomagnetic convention): the inclination is positive
when the field points down, so it is negative south of the magnetic equator.

A magnetic tool measures the azimuth of the hole from the horizontal component of the field it
sees. Magnetite near the tool adds a local field: the tool then reads from an *apparent* north,
and its total field and field dip depart from the reference. Those departures are what a survey
QC compares; an azimuth error from a disturbance at right angles to the field changes neither
much, so the comparison cannot catch every disturbed reading.
"""

import math
from dataclasses import dataclass
from datetime import date

DAYS_PER_YEAR = 365.25


@dataclass(frozen=True)
class FieldValue:
    """Declination (east positive), inclination (down positive) and total intensity."""

    declination_deg: float
    inclination_deg: float
    total_field_nt: float

    def components(self) -> tuple[float, float, float]:
        """North, east and down components in nT."""
        d, i = math.radians(self.declination_deg), math.radians(self.inclination_deg)
        h = self.total_field_nt * math.cos(i)
        return h * math.cos(d), h * math.sin(d), self.total_field_nt * math.sin(i)

    @property
    def horizontal_nt(self) -> float:
        """Horizontal intensity H = F cos I."""
        return self.total_field_nt * math.cos(math.radians(self.inclination_deg))


@dataclass(frozen=True)
class GeomagneticReference:
    """One field-model query at the site with its secular variation."""

    epoch: date
    declination_deg: float
    inclination_deg: float
    total_field_nt: float
    declination_rate_deg_per_yr: float = 0.0
    inclination_rate_deg_per_yr: float = 0.0
    total_field_rate_nt_per_yr: float = 0.0

    def years_from_epoch(self, day: date) -> float:
        """Signed time from the query date, in years."""
        return (day - self.epoch).days / DAYS_PER_YEAR

    def at(self, day: date) -> FieldValue:
        """The reference field on ``day`` (linear in time)."""
        dt = self.years_from_epoch(day)
        if dt == 0.0:
            return FieldValue(self.declination_deg, self.inclination_deg, self.total_field_nt)
        return FieldValue(
            self.declination_deg + self.declination_rate_deg_per_yr * dt,
            self.inclination_deg + self.inclination_rate_deg_per_yr * dt,
            self.total_field_nt + self.total_field_rate_nt_per_yr * dt,
        )


def apparent_field(reference: FieldValue, disturbance_nt: tuple[float, float, float]) -> FieldValue:
    """The field a tool sees: reference plus a local disturbance (north, east, down, nT)."""
    n, e, z = reference.components()
    n, e, z = n + disturbance_nt[0], e + disturbance_nt[1], z + disturbance_nt[2]
    h = math.hypot(n, e)
    return FieldValue(
        declination_deg=math.degrees(math.atan2(e, n)),
        inclination_deg=math.degrees(math.atan2(z, h)),
        total_field_nt=math.sqrt(n * n + e * e + z * z),
    )


def magnetic_reading(true_azimuth_deg: float, apparent_declination_deg: float) -> float:
    """What a magnetic tool reads for a hole of the given true azimuth: ``true - declination``."""
    return (true_azimuth_deg - apparent_declination_deg) % 360.0
