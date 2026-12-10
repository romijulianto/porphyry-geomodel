"""The synthetic project DTM: the true ground surface plus a small smooth survey error.

A real DTM (lidar or photogrammetry) differs from the ground by a metre or two; collar RLs from
DGPS differ from it by about as much. The check of collar elevations against the DTM therefore
uses a tolerance of several metres, and a collar that is tens of metres off is a real error.
"""

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.geology import GeologyModel

Array = NDArray[np.float64]
DTM_ERROR_AMPLITUDE_M = 1.2


class SyntheticDtm:
    """Terrain model (RL, mine grid) used to check collar elevations."""

    def __init__(self, config: SyntheticConfig) -> None:
        """Share the topography of the deposit geometry."""
        self._geology = GeologyModel(config)

    def __call__(self, x: Array, y: Array) -> Array:
        """DTM level (RL) at plan positions."""
        error = DTM_ERROR_AMPLITUDE_M * np.sin(x / 37.0) * np.cos(y / 41.0)
        return np.asarray(self._geology.topography(x, y) + error, dtype=float)
