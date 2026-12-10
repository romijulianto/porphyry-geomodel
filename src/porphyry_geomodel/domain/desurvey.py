"""Minimum-curvature desurvey.

Between two survey stations the hole follows a circular arc (the smoothest path that honours
both orientations). Positions at any depth along the arc are exact for circular holes.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

_SMALL_ANGLE = 1e-9


def direction_vector(azimuth_deg: ArrayLike, dip_deg: ArrayLike) -> NDArray[np.float64]:
    """Unit direction (east, north, up) of a hole; dip is negative downwards."""
    azimuth = np.radians(np.asarray(azimuth_deg, dtype=float))
    inclination = np.radians(90.0 + np.asarray(dip_deg, dtype=float))  # from vertical-down
    return np.stack(
        [
            np.sin(inclination) * np.sin(azimuth),
            np.sin(inclination) * np.cos(azimuth),
            -np.cos(inclination),
        ],
        axis=-1,
    )


def _ratio_factor(dogleg: NDArray[np.float64]) -> NDArray[np.float64]:
    """tan(DL/2)/(DL/2), with the series limit of 1 for a straight segment."""
    half = dogleg / 2.0
    safe = np.where(half < _SMALL_ANGLE, 1.0, half)
    return np.where(half < _SMALL_ANGLE, 1.0, np.tan(safe) / safe)


@dataclass(frozen=True)
class DesurveyedTrace:
    """Station coordinates of a hole plus interpolation to any depth."""

    depths: NDArray[np.float64]
    directions: NDArray[np.float64]
    positions: NDArray[np.float64]

    def positions_at(self, depths: ArrayLike) -> NDArray[np.float64]:
        """Coordinates (x, y, z) at the given depths; straight beyond the last station."""
        d = np.atleast_1d(np.asarray(depths, dtype=float))
        n = len(self.depths)
        idx = np.clip(np.searchsorted(self.depths, d, side="right") - 1, 0, n - 1)
        out = np.empty((len(d), 3))
        last = idx >= n - 1
        if np.any(last):
            out[last] = (
                self.positions[-1]
                + (d[last] - self.depths[-1])[:, None] * self.directions[-1][None, :]
            )
        inner = ~last
        if np.any(inner):
            i = idx[inner]
            v1, v2 = self.directions[i], self.directions[i + 1]
            seg = self.depths[i + 1] - self.depths[i]
            length = d[inner] - self.depths[i]
            t = length / seg
            dogleg = np.arccos(np.clip(np.sum(v1 * v2, axis=1), -1.0, 1.0))
            sin_dl = np.sin(dogleg)
            straight = sin_dl < _SMALL_ANGLE
            denominator = np.where(straight, 1.0, sin_dl)
            slerp = (
                np.sin((1 - t) * dogleg)[:, None] * v1 + np.sin(t * dogleg)[:, None] * v2
            ) / denominator[:, None]
            lerp = (1 - t)[:, None] * v1 + t[:, None] * v2
            lerp /= np.linalg.norm(lerp, axis=1)[:, None]
            vt = np.where(straight[:, None], lerp, slerp)
            rf = _ratio_factor(t * dogleg)
            out[inner] = self.positions[i] + (length / 2.0 * rf)[:, None] * (v1 + vt)
        return out


def desurvey(
    collar_xyz: Sequence[float],
    depths: ArrayLike,
    azimuths: ArrayLike,
    dips: ArrayLike,
) -> DesurveyedTrace:
    """Compute the trace of a hole from its collar and survey stations (minimum curvature).

    If the first station is deeper than zero, its orientation is used from the collar down.
    """
    d = np.asarray(depths, dtype=float)
    az = np.asarray(azimuths, dtype=float)
    dp = np.asarray(dips, dtype=float)
    if d.size == 0:
        raise ValueError("desurvey needs at least one survey station")
    if np.any(np.diff(d) <= 0):
        raise ValueError("survey depths must be strictly increasing")
    if d[0] > 0.0:
        d, az, dp = np.r_[0.0, d], np.r_[az[0], az], np.r_[dp[0], dp]
    v = direction_vector(az, dp)
    positions = np.empty((len(d), 3))
    positions[0] = np.asarray(collar_xyz, dtype=float)
    if len(d) > 1:
        dogleg = np.arccos(np.clip(np.sum(v[:-1] * v[1:], axis=1), -1.0, 1.0))
        step = (np.diff(d) / 2.0 * _ratio_factor(dogleg))[:, None] * (v[:-1] + v[1:])
        positions[1:] = positions[0] + np.cumsum(step, axis=0)
    return DesurveyedTrace(depths=d, directions=v, positions=positions)
