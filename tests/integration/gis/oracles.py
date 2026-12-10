"""Independent computations the live PostGIS results are compared with (numpy and shapely only)."""

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def point_triangle_distance(p: Array, a: Array, b: Array, c: Array) -> float:
    """Distance from a 3D point to a 3D triangle (closest point by barycentric regions).

    Ericson, "Real-Time Collision Detection" (2005), section 5.1.5, ClosestPtPointTriangle.
    """
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = float(ab @ ap), float(ac @ ap)
    if d1 <= 0 and d2 <= 0:
        return float(np.linalg.norm(p - a))
    bp = p - b
    d3, d4 = float(ab @ bp), float(ac @ bp)
    if d3 >= 0 and d4 <= d3:
        return float(np.linalg.norm(p - b))
    vc = d1 * d4 - d3 * d2
    if vc <= 0 <= d1 and d3 <= 0:
        return float(np.linalg.norm(p - (a + ab * d1 / (d1 - d3))))
    cp = p - c
    d5, d6 = float(ab @ cp), float(ac @ cp)
    if d6 >= 0 and d5 <= d6:
        return float(np.linalg.norm(p - c))
    vb = d5 * d2 - d1 * d6
    if vb <= 0 <= d2 and d6 <= 0:
        return float(np.linalg.norm(p - (a + ac * d2 / (d2 - d6))))
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return float(np.linalg.norm(p - (b + (c - b) * w)))
    denom = 1.0 / (va + vb + vc)
    closest = a + ab * (vb * denom) + ac * (vc * denom)
    return float(np.linalg.norm(p - closest))


def distance_to_surface(p: Array, triangles: Array) -> float:
    """Smallest distance from ``p`` to any triangle of ``triangles`` with shape ``(n, 3, 3)``."""
    return min(point_triangle_distance(p, t[0], t[1], t[2]) for t in triangles)
