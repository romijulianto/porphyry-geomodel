"""Euclidean distance transform of a block grid (``scipy.ndimage``)."""

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage


class EuclideanDistanceTransform:
    """Distance from each cell centre to the nearest cell of a mask (0 inside it)."""

    def distance(
        self, mask: NDArray[np.bool_], spacing: tuple[float, float, float]
    ) -> NDArray[np.float64]:
        """Exact Euclidean distances with anisotropic cell ``spacing``."""
        if not mask.any():
            return np.full(mask.shape, np.inf)
        out: NDArray[np.float64] = ndimage.distance_transform_edt(~mask, sampling=spacing)
        return out
