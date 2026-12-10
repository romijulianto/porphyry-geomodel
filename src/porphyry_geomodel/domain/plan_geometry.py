"""Plan-view (2D) geometry on arrays: convex hull, distances to polygons and lines."""

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]


def convex_hull(x: ArrayLike, y: ArrayLike) -> Array:
    """Convex hull (Andrew's monotone chain), counter-clockwise, shape ``(n, 2)``."""
    pts = sorted({(float(a), float(b)) for a, b in zip(np.ravel(x), np.ravel(y), strict=True)})
    if len(pts) < 3:
        return np.array(pts, dtype=float).reshape(-1, 2)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.array(lower[:-1] + upper[:-1], dtype=float)


def distance_to_segments(px: Array, py: Array, ring: Array) -> Array:
    """Distance from points to the closed polyline ``ring`` (shape ``(n, 2)``)."""
    a = ring
    b = np.roll(ring, -1, axis=0)
    ab = b - a
    denom = np.maximum(np.sum(ab * ab, axis=1), 1e-12)
    x, y = px[..., None], py[..., None]
    t = np.clip(((x - a[:, 0]) * ab[:, 0] + (y - a[:, 1]) * ab[:, 1]) / denom, 0.0, 1.0)
    dx = x - (a[:, 0] + t * ab[:, 0])
    dy = y - (a[:, 1] + t * ab[:, 1])
    return np.asarray(np.sqrt(np.min(dx * dx + dy * dy, axis=-1)), dtype=float)


def inside_convex(px: Array, py: Array, hull: Array) -> NDArray[np.bool_]:
    """True for points inside (or on) a counter-clockwise convex polygon."""
    a = hull
    b = np.roll(hull, -1, axis=0)
    x, y = px[..., None], py[..., None]
    cross = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])
    return np.asarray(np.all(cross >= -1e-9, axis=-1), dtype=bool)


def signed_distance_to_hull(px: Array, py: Array, hull: Array) -> Array:
    """Distance to the hull boundary: positive inside, negative outside."""
    if len(hull) < 3:
        d = np.sqrt((px[..., None] - hull[:, 0]) ** 2 + (py[..., None] - hull[:, 1]) ** 2)
        return np.asarray(-np.min(d, axis=-1), dtype=float)
    d = distance_to_segments(px, py, hull)
    return np.asarray(np.where(inside_convex(px, py, hull), d, -d), dtype=float)


def distance_to_line(px: Array, py: Array, x0: float, y0: float, azimuth_deg: float) -> Array:
    """Perpendicular distance from points to an infinite line through (x0, y0)."""
    az = np.radians(azimuth_deg)
    nx, ny = np.cos(az), -np.sin(az)  # unit normal to a line with the given azimuth
    return np.asarray(np.abs((px - x0) * nx + (py - y0) * ny), dtype=float)
