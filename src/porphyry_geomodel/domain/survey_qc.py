"""Downhole survey QC: magnetic stations disturbed by magnetite, and their azimuth replacement.

A magnetic tool reports, with each reading, the total field and the dip of the field it saw. A
station whose values depart from the reference field of the survey date by more than the limits
is *disturbed*: its azimuth is not trusted. Its dip (the inclination of the hole, from the
accelerometers) does not depend on the magnetic field and is kept.

The azimuth of a disturbed station is replaced by linear interpolation, in depth, between the
nearest undisturbed stations above and below (the short way round north); beyond the last
undisturbed station the nearest one is held. Interpolation keeps the measured dip and the hole's
trace; quarantining the station would throw the valid dip away, and in a hole whose deeper
stations are all disturbed would leave nothing to desurvey.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.domain.geomagnetic import FieldValue


@dataclass(frozen=True)
class MagneticQcLimits:
    """Largest accepted departure from the reference field (set by judgement, configured)."""

    total_field_nt: float = 300.0
    dip_deg: float = 0.5


@dataclass(frozen=True)
class FieldDeparture:
    """Measured minus reference total field and field dip at one station."""

    total_field_nt: float | None
    dip_deg: float | None
    disturbed: bool


def field_departure(
    measured_field_nt: float | None,
    measured_dip_deg: float | None,
    reference: FieldValue,
    limits: MagneticQcLimits,
) -> FieldDeparture:
    """Compare one station with the reference; a station without QC values counts as disturbed."""
    if measured_field_nt is None or measured_dip_deg is None:
        return FieldDeparture(None, None, True)
    d_field = measured_field_nt - reference.total_field_nt
    d_dip = measured_dip_deg - reference.inclination_deg
    disturbed = abs(d_field) > limits.total_field_nt or abs(d_dip) > limits.dip_deg
    return FieldDeparture(d_field, d_dip, disturbed)


def interpolate_azimuths(
    depths: Sequence[float], azimuths: Sequence[float], good: Sequence[bool]
) -> list[float] | None:
    """Azimuths with every station that is not ``good`` interpolated from the good ones.

    Returns ``None`` when no station is good (nothing to interpolate from).
    """
    d = np.asarray(depths, dtype=float)
    a = np.asarray(azimuths, dtype=float)
    ok = np.asarray(good, dtype=bool)
    if not ok.any():
        return None
    unwrapped = np.degrees(np.unwrap(np.radians(a[ok])))
    filled = np.interp(d, d[ok], unwrapped)  # np.interp holds the end values
    out = np.where(ok, a, filled % 360.0)
    return [float(v) for v in out]
