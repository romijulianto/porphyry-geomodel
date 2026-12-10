"""Composite entity: a fixed-length, length-weighted average of samples inside one domain."""

from dataclasses import dataclass, field


@dataclass(frozen=True, kw_only=True)
class Composite:
    """A composite interval of a hole.

    ``cu_length``/``au_length`` are the sample metres that carried a grade; they are the weights
    that make metal conservation exact. ``*_capped`` hold the grade after capping.
    """

    hole_id: str
    from_m: float
    to_m: float
    domain: str
    cu_pct: float | None
    au_ppm: float | None
    cu_length: float
    au_length: float
    cu_capped_pct: float | None = None
    au_capped_ppm: float | None = None
    x: float = field(default=float("nan"))
    y: float = field(default=float("nan"))
    z: float = field(default=float("nan"))

    @property
    def length(self) -> float:
        """Composite length in metres."""
        return self.to_m - self.from_m
