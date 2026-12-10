"""``ContourTracer`` adapter: iso-lines of a masked grid with ``contourpy`` (a matplotlib dependency)."""

from collections.abc import Sequence

import contourpy
import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


class ContourpyTracer:
    """Marching squares on the block-centre grid; ``nan`` cells are masked out."""

    def trace(
        self, x: Array, y: Array, grid: Array, levels: Sequence[float]
    ) -> dict[float, list[Array]]:
        """Polylines ``(n, 2)`` in the coordinates of ``x`` and ``y`` for each level."""
        if len(x) < 2 or len(y) < 2:
            return {float(lv): [] for lv in levels}
        masked = np.ma.masked_invalid(grid)
        gen = contourpy.contour_generator(
            x, y, masked, name="serial", line_type=contourpy.LineType.Separate
        )
        return {float(lv): [np.asarray(p, dtype=float) for p in gen.lines(lv)] for lv in levels}
