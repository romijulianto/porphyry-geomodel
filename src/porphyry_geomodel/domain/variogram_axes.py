"""Variogram axes in the order of their ranges, and the angle conventions of the export (AC94).

A fitted model keeps the axes of its *fitting frame* (``VariogramModel.axes``), numbered in the
order of the fitted orientation. A practitioner reads a model by its **principal form**: for
each structure, the axes ordered major >= semi-major >= minor by range, with the direction of
each axis. Because the structures share one frame, the principal axes of every structure are a
permutation of the same three lines; each structure may order them differently.

Directions are lines (trend clockwise from mine-grid north, plunge positive downwards); a line
is reported pointing down, or as given when horizontal. Three angle sets are derived:

- :func:`frame_angles`: this project's convention (``rotation_axes``): azimuth and plunge of the
  major axis, then a rotation of the semi-major axis about the major axis, measured from the
  horizontal line at azimuth + 90 towards the third axis of that frame.
- :func:`datamine_zxy_angles`: three rotations about Z, the new X and the new Y (``VAXIS`` 3, 1,
  2), each clockwise when viewed along the positive axis towards the origin, after which X, Y and
  Z lie on the semi-major, major and minor axes.
- :func:`plane_orientation`: dip and dip azimuth of the plane of the major and semi-major axes,
  and the pitch of the major axis in that plane from its strike (dip azimuth - 90) towards the
  down-dip line, 0 to 180 degrees.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.variography import VariogramModel, direction_vector

Array = NDArray[np.float64]
_FLAT = 1e-12


def _down(v: Array) -> Array:
    """The same line pointing down (unchanged when horizontal within rounding)."""
    v = np.asarray(v, dtype=float)
    return -v if v[2] > _FLAT else v


def line_direction(v: Array) -> tuple[float, float]:
    """Trend (degrees clockwise from north, 0 to 360) and plunge (0 to 90, down) of a line."""
    d = _down(v)
    if abs(d[2]) < _FLAT:
        d = np.array([d[0], d[1], 0.0])
    trend = float(np.degrees(np.arctan2(d[0], d[1])) % 360.0)
    plunge = float(np.degrees(np.arcsin(np.clip(-d[2], -1.0, 1.0))))
    if abs(plunge - 90.0) < 1e-9:
        trend = 0.0  # a vertical line has no trend
    return trend, plunge


def frame_angles(major: Array, semi: Array) -> tuple[float, float, float]:
    """Azimuth, plunge and rotation (``rotation_axes``) that put axes 1 and 2 on these lines."""
    m = _down(major)
    az, plunge = line_direction(m)
    m = direction_vector(az, plunge)  # the same line, rebuilt from its rounded description
    across = direction_vector(az + 90.0, 0.0)
    normal = np.cross(across, m)
    s = np.asarray(semi, dtype=float)
    rotation = float(np.degrees(np.arctan2(s @ normal, s @ across)) % 180.0)
    return az, plunge, rotation


@dataclass(frozen=True)
class PrincipalStructure:
    """One structure with its axes ordered by range: major >= semi-major >= minor."""

    kind: str
    sill: float
    ranges: tuple[float, float, float]
    axes: Array  # rows: unit vectors of the major, semi-major and minor axes (pointing down)
    zonal: tuple[bool, bool, bool]  # ordered like ``ranges``: which range is a declared cap
    azimuth_deg: float
    plunge_deg: float
    rotation_deg: float


def _order(ranges: tuple[float, float, float]) -> NDArray[np.int64]:
    """Axis indices from the longest to the shortest range (ties keep the frame order)."""
    return np.argsort(-np.asarray(ranges, dtype=float), kind="stable")


def principal_structures(model: VariogramModel) -> tuple[PrincipalStructure, ...]:
    """Each structure of ``model`` with its axes ordered by range and angles that match."""
    frame = model.axes()
    out = []
    for s in model.structures:
        order = _order(s.ranges)
        axes = np.array([_down(frame[i]) for i in order])
        az, plunge, rotation = frame_angles(axes[0], axes[1])
        ranges = (float(s.ranges[order[0]]), float(s.ranges[order[1]]), float(s.ranges[order[2]]))
        zonal = (bool(s.zonal[order[0]]), bool(s.zonal[order[1]]), bool(s.zonal[order[2]]))
        out.append(PrincipalStructure(s.kind, s.sill, ranges, axes, zonal, az, plunge, rotation))
    return tuple(out)


@dataclass(frozen=True)
class SharedFrame:
    """One set of axes for every structure: what a package with one rotation per model takes.

    The axes are ordered by the ranges of the ``dominant`` structure (the largest sill); every
    structure gives its ranges along those same three lines, so a structure whose own order
    differs has, for example, a "minor" range longer than its "major" one.
    """

    axes: Array  # rows: the dominant structure's major, semi-major and minor axes
    ranges: tuple[tuple[float, float, float], ...]
    zonal: tuple[tuple[bool, bool, bool], ...]
    dominant: int


def shared_frame(model: VariogramModel) -> SharedFrame:
    """The fitting frame permuted so its axes follow the dominant structure's order."""
    sills = [s.sill for s in model.structures]
    dominant = int(np.argmax(sills))
    order = _order(model.structures[dominant].ranges)
    frame = model.axes()
    axes = np.array([_down(frame[i]) for i in order])
    ranges = tuple(
        (float(s.ranges[order[0]]), float(s.ranges[order[1]]), float(s.ranges[order[2]]))
        for s in model.structures
    )
    zonal = tuple(
        (bool(s.zonal[order[0]]), bool(s.zonal[order[1]]), bool(s.zonal[order[2]]))
        for s in model.structures
    )
    return SharedFrame(axes, ranges, zonal, dominant)


def datamine_zxy_angles(x_axis: Array, y_axis: Array) -> tuple[float, float, float]:
    """Angles about Z, the new X and the new Y that turn X and Y onto the given lines.

    Each rotation is clockwise when viewed along the positive rotation axis towards the origin
    (a negative angle under the right-hand rule). The first is an azimuth (Y onto the trend of
    ``y_axis``), the second a dip about the new X (Y down onto its plunge), the third turns X
    about the new Y onto ``x_axis``. Z follows as X cross Y. The second angle is 0 to 90.
    """
    y = _down(y_axis)
    a, b = line_direction(y)
    ar, br = np.radians(a), np.radians(b)
    x2 = np.array([np.cos(ar), -np.sin(ar), 0.0])  # X after the first two rotations
    z2 = np.array([np.sin(ar) * np.sin(br), np.cos(ar) * np.sin(br), np.cos(br)])
    x = np.asarray(x_axis, dtype=float)
    c = float(np.degrees(np.arctan2(x @ z2, x @ x2)))
    if c > 90.0:  # X and -X are the same line: keep the third angle in (-90, 90]
        c -= 180.0
    elif c <= -90.0:
        c += 180.0
    return a, b, c


def plane_orientation(major: Array, semi: Array, minor: Array) -> tuple[float, float, float]:
    """Dip, dip azimuth of the plane of ``major`` and ``semi``, and the pitch of ``major`` in it.

    The pole of the plane is ``minor``. The pitch is measured in the plane from the strike line
    (dip azimuth - 90, so the plane dips to the right of it) towards the down-dip line.
    ``semi`` only fixes which plane is meant and is not used otherwise.
    """
    del semi
    n = np.asarray(minor, dtype=float)
    if n[2] < -_FLAT:
        n = -n  # the upward pole
    dip = float(np.degrees(np.arccos(np.clip(n[2], -1.0, 1.0))))
    dip_azimuth = float(np.degrees(np.arctan2(n[0], n[1])) % 360.0) if dip > 1e-9 else 0.0
    strike = direction_vector(dip_azimuth - 90.0, 0.0)
    down_dip = direction_vector(dip_azimuth, dip)
    m = np.asarray(major, dtype=float)
    along, across = float(m @ down_dip), float(m @ strike)
    if along < -_FLAT or (abs(along) <= _FLAT and across < 0):
        along, across = -along, -across
    pitch = float(np.degrees(np.arctan2(along, across)) % 180.0)
    return dip, dip_azimuth, pitch
