"""Selection of the samples used for one block from a distance-sorted candidate list.

The candidates of every block come from a spatial index sorted by (anisotropic) distance. The
rules applied here, all vectorised over blocks:

- at most ``max_per_hole`` samples of one hole (stops one hole from filling the neighbourhood and
  forces the estimate to look at several holes);
- at most ``max_samples`` samples in total (the nearest ones that pass the previous rule);
- a block needs at least ``min_samples`` of them, otherwise it is left unestimated.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Neighbourhood:
    """Chosen samples per block (``keep`` over the candidate columns) and drilling support."""

    keep: NDArray[np.bool_]
    n_samples: NDArray[np.int64]
    n_holes: NDArray[np.int64]
    hole_distance: (
        Array  # mean distance to the nearest sample of each of the (up to 3) nearest holes
    )


def rank_within_hole(hole_ids: NDArray[np.int64], valid: NDArray[np.bool_]) -> NDArray[np.int64]:
    """Position of each candidate among the candidates of its own hole (0 = nearest of the hole)."""
    nb, k = hole_ids.shape
    big = np.iinfo(np.int64).max
    keys = np.where(valid, hole_ids, big)
    order = np.argsort(keys, axis=1, kind="stable")
    sorted_keys = np.take_along_axis(keys, order, axis=1)
    new_group = np.ones((nb, k), dtype=bool)
    new_group[:, 1:] = sorted_keys[:, 1:] != sorted_keys[:, :-1]
    positions = np.broadcast_to(np.arange(k), (nb, k))
    start = np.maximum.accumulate(np.where(new_group, positions, 0), axis=1)
    rank_sorted = positions - start
    rank = np.empty((nb, k), dtype=np.int64)
    np.put_along_axis(rank, order, rank_sorted, axis=1)
    return rank


def select_neighbours(
    hole_ids: NDArray[np.int64],
    distance: Array,
    min_samples: int,
    max_samples: int,
    max_per_hole: int,
) -> Neighbourhood:
    """Apply the neighbourhood rules to candidates sorted by increasing ``distance``.

    ``distance`` is ``inf`` for padding. ``hole_ids`` holds any integer for padding.
    """
    valid = np.isfinite(distance)
    rank = rank_within_hole(hole_ids, valid)
    ok = valid & (rank < max_per_hole)
    keep = ok & (np.cumsum(ok, axis=1) <= max_samples)
    n_samples = keep.sum(axis=1)
    enough = n_samples >= min_samples
    keep &= enough[:, None]
    n_samples = np.where(enough, n_samples, 0)
    first_of_hole = keep & (rank == 0)
    n_holes = first_of_hole.sum(axis=1)
    nearest3 = first_of_hole & (np.cumsum(first_of_hole, axis=1) <= 3)
    count = nearest3.sum(axis=1)
    total = np.where(nearest3, np.where(np.isfinite(distance), distance, 0.0), 0.0).sum(axis=1)
    hole_distance = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return Neighbourhood(keep, n_samples.astype(np.int64), n_holes.astype(np.int64), hole_distance)
