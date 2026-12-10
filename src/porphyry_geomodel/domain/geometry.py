"""CRS-free geometry helpers."""

import numpy as np
from numpy.typing import NDArray


def plane_fit_residuals(
    xy: NDArray[np.float64], z: NDArray[np.float64], k: int = 10
) -> NDArray[np.float64]:
    """Residual of each point against a robust plane fitted to its ``k`` nearest neighbours.

    The point itself is excluded from the fit, and neighbours that are themselves outliers are
    trimmed (median absolute deviation) so a single bad value does not contaminate its neighbours.
    """
    n = len(z)
    k = min(k, n - 1)
    residuals = np.zeros(n)
    for i in range(n):
        d = np.hypot(xy[:, 0] - xy[i, 0], xy[:, 1] - xy[i, 1])
        d[i] = np.inf
        nn = np.argsort(d)[:k]
        a = np.column_stack([np.ones(k), xy[nn, 0] - xy[i, 0], xy[nn, 1] - xy[i, 1]])
        keep = np.ones(k, dtype=bool)
        coeffs = np.zeros(3)
        for _ in range(3):
            coeffs = np.linalg.lstsq(a[keep], z[nn][keep], rcond=None)[0]
            r = z[nn] - a @ coeffs
            scale = max(3.0 * 1.4826 * float(np.median(np.abs(r[keep]))), 1.0)
            new_keep = np.abs(r) <= scale
            if new_keep.sum() < 4 or np.array_equal(new_keep, keep):
                break
            keep = new_keep
        residuals[i] = z[i] - coeffs[0]
    return residuals
