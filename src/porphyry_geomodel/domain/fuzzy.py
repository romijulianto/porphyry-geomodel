"""Fuzzy-logic evidence combination for knowledge-driven prospectivity mapping."""

from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]


def linear_membership(x: ArrayLike, low: float, high: float) -> Array:
    """0 at or below ``low``, 1 at or above ``high``, linear between (``low < high`` increasing).

    If ``low > high`` the function is decreasing (1 at or below ``high``, 0 at or above ``low``).
    NaN input stays NaN.
    """
    if low == high:
        raise ValueError("low and high must differ")
    v = np.asarray(x, dtype=float)
    return np.asarray(np.clip((v - low) / (high - low), 0.0, 1.0), dtype=float)


def fuzzy_gamma(
    memberships: Mapping[str, ArrayLike],
    weights: Mapping[str, float],
    gamma: float,
    floor: float = 0.01,
) -> Array:
    """Weighted fuzzy gamma operator.

    With weights normalised to sum 1: ``product = prod(mu_i ** w_i)`` (weighted geometric mean,
    an AND), ``sum = 1 - prod((1 - mu_i) ** w_i)`` (a weighted OR). The result is
    ``sum ** gamma * product ** (1 - gamma)``: gamma = 0 is the AND, gamma = 1 the OR.
    Memberships are floored at ``floor`` so one missing clue cannot veto the others.
    """
    if not 0.0 <= gamma <= 1.0:
        raise ValueError("gamma must be in [0, 1]")
    total = float(sum(weights[k] for k in memberships))
    if total <= 0.0:
        raise ValueError("weights must sum to a positive number")
    arrays: Sequence[tuple[Array, float]] = [
        (np.clip(np.asarray(m, dtype=float), floor, 1.0), weights[k] / total)
        for k, m in memberships.items()
    ]
    product = np.ones_like(arrays[0][0])
    complement = np.ones_like(arrays[0][0])
    for mu, w in arrays:
        product = product * mu**w
        complement = complement * (1.0 - mu) ** w
    return np.asarray((1.0 - complement) ** gamma * product ** (1.0 - gamma), dtype=float)
