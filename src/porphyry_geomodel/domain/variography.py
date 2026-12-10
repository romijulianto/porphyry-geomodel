"""Variogram models: nugget plus up to a few nested anisotropic structures.

Geometry: the first (major) axis is horizontal at ``azimuth_deg`` (clockwise from north, the
direction of the stock elongation), the second axis is horizontal and perpendicular to it, the
third axis is vertical. Each structure has one range per axis. ``exponential`` structures use the
*practical* range (the distance at which the correlation falls to 5 %), ``spherical`` ones the
true range. Coordinates are east, north, RL in metres.
"""

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]
KINDS = ("spherical", "exponential")


@dataclass(frozen=True)
class Structure:
    """One nested structure: partial sill and ranges (major, semi-major, vertical axes)."""

    kind: str
    sill: float
    ranges: tuple[float, float, float]

    def __post_init__(self) -> None:
        """Reject unknown shapes and non-positive ranges or negative sills."""
        if self.kind not in KINDS:
            raise ValueError(f"unknown structure {self.kind!r}; use one of {KINDS}")
        if self.sill < 0 or min(self.ranges) <= 0:
            raise ValueError("sill must be >= 0 and ranges > 0")


def _shape(kind: str, h: Array) -> Array:
    """Correlation (1 at zero lag) of a unit-range structure at reduced distance ``h``."""
    if kind == "spherical":
        return np.where(h < 1.0, 1.0 - 1.5 * h + 0.5 * h**3, 0.0)
    return np.exp(-3.0 * h)


@dataclass(frozen=True)
class VariogramModel:
    """``gamma(h) = nugget + sum sill_i * (1 - corr_i(h))`` for ``h > 0``."""

    nugget: float
    structures: tuple[Structure, ...]
    azimuth_deg: float = 315.0
    element: str = ""
    domain: str = ""
    transform: str = "none"
    meta: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def total_sill(self) -> float:
        """Nugget plus the partial sills."""
        return self.nugget + sum(s.sill for s in self.structures)

    @property
    def structural_sill(self) -> float:
        """Sum of the partial sills (the continuous part of the covariance)."""
        return sum(s.sill for s in self.structures)

    def axes(self) -> Array:
        """Rows are the unit vectors of the major, semi-major and vertical axes."""
        a = np.radians(self.azimuth_deg)
        return np.array(
            [[np.sin(a), np.cos(a), 0.0], [np.cos(a), -np.sin(a), 0.0], [0.0, 0.0, 1.0]]
        )

    def _reduced(self, d: Array, s: Structure) -> Array:
        local = d @ self.axes().T
        return np.sqrt(np.sum((local / np.asarray(s.ranges)) ** 2, axis=-1))

    def structural_covariance(self, d: Array) -> Array:
        """Covariance of the structures only (no nugget) for separation vectors ``d (..., 3)``."""
        out = np.zeros(d.shape[:-1])
        for s in self.structures:
            out = out + s.sill * _shape(s.kind, self._reduced(d, s))
        return out

    def covariance(self, d: Array) -> Array:
        """Full covariance: the nugget applies only at zero separation."""
        c = self.structural_covariance(d)
        zero = np.all(d == 0.0, axis=-1)
        return np.where(zero, c + self.nugget, c)

    def variogram(self, d: Array) -> Array:
        """Semivariogram for separation vectors ``d (..., 3)`` (0 at zero lag)."""
        g = self.structural_sill - self.structural_covariance(d) + self.nugget
        return np.where(np.all(d == 0.0, axis=-1), 0.0, g)

    def effective_ranges(self) -> tuple[float, float, float]:
        """Largest range along each axis over the structures."""
        r = np.max([s.ranges for s in self.structures], axis=0)
        return (float(r[0]), float(r[1]), float(r[2]))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dictionary."""
        return {
            "element": self.element,
            "domain": self.domain,
            "transform": self.transform,
            "azimuth_deg": self.azimuth_deg,
            "nugget": self.nugget,
            "structures": [
                {"kind": s.kind, "sill": s.sill, "ranges_m": list(s.ranges)}
                for s in self.structures
            ],
            "total_sill": self.total_sill,
            "effective_ranges_m": list(self.effective_ranges()),
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VariogramModel":
        """Inverse of :meth:`to_dict`."""
        return cls(
            nugget=float(data["nugget"]),
            structures=tuple(
                Structure(s["kind"], float(s["sill"]), tuple(float(r) for r in s["ranges_m"]))  # type: ignore[arg-type]
                for s in data["structures"]
            ),
            azimuth_deg=float(data["azimuth_deg"]),
            element=str(data.get("element", "")),
            domain=str(data.get("domain", "")),
            transform=str(data.get("transform", "none")),
            meta=dict(data.get("meta", {})),
        )


@dataclass(frozen=True)
class ExperimentalVariogram:
    """Experimental semivariogram of one direction (lag centres, values, pair counts)."""

    direction: str
    lags: Array
    gamma: Array
    pairs: Array


def direction_vector(azimuth_deg: float, dip_deg: float) -> Array:
    """Unit vector of a direction: azimuth clockwise from north, dip positive downwards."""
    a, d = np.radians(azimuth_deg), np.radians(dip_deg)
    return np.array([np.sin(a) * np.cos(d), np.cos(a) * np.cos(d), -np.sin(d)])


def model_gamma_along(model: VariogramModel, direction: Array, lags: Array) -> Array:
    """Model semivariogram along a direction at the given lags."""
    d = lags[:, None] * np.asarray(direction)[None, :]
    return model.variogram(d)
