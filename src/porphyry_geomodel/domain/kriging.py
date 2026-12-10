"""Ordinary kriging of blocks from a padded neighbourhood of samples (pure numpy, batched).

For each block the system ``[C 1; 1' 0] [w; mu] = [c; 1]`` is solved, where ``C`` is the sample
covariance matrix (nugget on the diagonal) and ``c`` the mean covariance between each sample and
the block, computed on a regular discretisation of the block. The nugget carries no covariance
between distinct points, so it is absent from ``c`` and from the block variance.

Per block the kriging variance ``C_VV - w'c - mu``, the Lagrange multiplier and the slope of the
regression of the true block grade on the estimate are returned (Vann, Jackson and Bertoli 2003):

    slope = (BV - KV + |mu|) / (BV - KV + 2 |mu|)

where BV is the block variance ``C_VV`` and KV the kriging variance.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.variography import VariogramModel

Array = NDArray[np.float64]


def discretisation_offsets(size: tuple[float, float, float], ndisc: tuple[int, int, int]) -> Array:
    """Centres of an ``ndisc`` regular sub-grid of a block, relative to the block centroid."""
    axes = [(np.arange(n) + 0.5) / n * s - 0.5 * s for s, n in zip(size, ndisc, strict=True)]
    gx, gy, gz = np.meshgrid(*axes, indexing="ij")
    return np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])


def block_variance(model: VariogramModel, offsets: Array) -> float:
    """Mean structural covariance between all pairs of discretisation points of one block."""
    d = offsets[:, None, :] - offsets[None, :, :]
    return float(model.structural_covariance(d).mean())


@dataclass(frozen=True)
class KrigingBatch:
    """Results of one batch (arrays of length ``n_blocks``)."""

    estimate: Array
    variance: Array
    lagrange: Array
    slope: Array
    weights: Array


def krige_batch(
    model: VariogramModel,
    centroids: Array,
    sample_xyz: Array,
    sample_values: Array,
    valid: NDArray[np.bool_],
    offsets: Array,
    bvar: float,
) -> KrigingBatch:
    """Ordinary kriging of ``nb`` blocks, each with up to ``k`` samples.

    ``sample_xyz (nb, k, 3)``, ``sample_values (nb, k)``; ``valid (nb, k)`` marks the real samples
    (the rest is padding and gets zero weight). Blocks without any valid sample return ``nan``.
    """
    nb, k = valid.shape
    rel = sample_xyz - centroids[:, None, :]
    # sample-sample covariance, nugget on the diagonal
    pair = rel[:, :, None, :] - rel[:, None, :, :]
    cmat = model.structural_covariance(pair)
    diag = np.arange(k)
    cmat[:, diag, diag] += model.nugget + 1e-10 * max(model.total_sill, 1e-12)
    # sample-block covariance averaged over the discretisation points
    to_pts = rel[:, :, None, :] - offsets[None, None, :, :]
    cvec = model.structural_covariance(to_pts).mean(axis=2)

    vmask = valid.astype(np.float64)
    both = vmask[:, :, None] * vmask[:, None, :]
    a = np.zeros((nb, k + 1, k + 1))
    a[:, :k, :k] = cmat * both
    a[:, diag, diag] = np.where(valid, a[:, diag, diag], 1.0)  # padding rows are identity
    a[:, :k, k] = vmask
    a[:, k, :k] = vmask
    b = np.zeros((nb, k + 1))
    b[:, :k] = cvec * vmask
    b[:, k] = 1.0
    empty = ~valid.any(axis=1)
    a[empty, k, k] = 1.0  # keep the system regular; the result is discarded below
    sol = np.linalg.solve(a, b[..., None])[..., 0]
    w, mu = sol[:, :k], sol[:, k]
    est = np.sum(w * np.where(valid, sample_values, 0.0), axis=1)
    var = np.maximum(bvar - np.sum(w * cvec * vmask, axis=1) - mu, 0.0)
    num = bvar - var + np.abs(mu)
    den = bvar - var + 2.0 * np.abs(mu)
    slope = np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)
    est[empty] = np.nan
    var[empty] = np.nan
    slope[empty] = np.nan
    mu[empty] = np.nan
    return KrigingBatch(est, var, mu, slope, w)


def kriging_efficiency(bvar: float, kvar: Array) -> Array:
    """Kriging efficiency ``(BV - KV) / BV`` (Krige 1996): 1 is perfect, below 0 is poor."""
    if bvar <= 0:
        return np.full(np.shape(kvar), np.nan)
    return (bvar - np.asarray(kvar, dtype=float)) / bvar


def simple_kriging_mean_weight(
    model: VariogramModel,
    centroids: Array,
    sample_xyz: Array,
    valid: NDArray[np.bool_],
    offsets: Array,
) -> Array:
    """Weight that simple kriging gives to the (known) mean: ``1 - sum of the SK weights``.

    Near 0, the data dominate; near 1, the estimate falls back on the mean, a sign that the
    neighbourhood or the block is too small for the data spacing (Rivoirard 1987).
    """
    k = valid.shape[1]
    rel = sample_xyz - centroids[:, None, :]
    pair = rel[:, :, None, :] - rel[:, None, :, :]
    cmat = model.structural_covariance(pair)
    diag = np.arange(k)
    cmat[:, diag, diag] += model.nugget + 1e-10 * max(model.total_sill, 1e-12)
    cvec = model.structural_covariance(rel[:, :, None, :] - offsets[None, None, :, :]).mean(axis=2)
    vmask = valid.astype(np.float64)
    a = cmat * (vmask[:, :, None] * vmask[:, None, :])
    a[:, diag, diag] = np.where(valid, a[:, diag, diag], 1.0)
    w = np.linalg.solve(a, (cvec * vmask)[..., None])[..., 0]
    out = 1.0 - np.sum(w * vmask, axis=1)
    out[~valid.any(axis=1)] = np.nan
    return out
