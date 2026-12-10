"""Maximum-value closure (ultimate pit) as a minimum cut with ``scipy.sparse.csgraph``.

Picard (1976): source -> block with capacity ``value`` for positive blocks, block -> sink with
capacity ``-value`` for negative ones, and an infinite arc from each block to every block that
must be mined before it. After the maximum flow, the blocks still reachable from the source in
the residual graph form the maximum-value closure, the Lerchs-Grossmann ultimate pit.
"""

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import breadth_first_order, maximum_flow

Array = NDArray[np.float64]
INT_LIMIT = 2**31 - 1


class MaxFlowClosureSolver:
    """Ultimate pit by maximum flow (``maximum_flow`` needs integer capacities)."""

    def __init__(self, resolution: float = 1e8) -> None:
        """Positive values are scaled so that their total is about ``resolution`` units."""
        self._resolution = resolution

    def solve(
        self, values: Array, arcs: tuple[NDArray[np.int64], NDArray[np.int64]]
    ) -> NDArray[np.bool_]:
        """Blocks of the maximum-value closure."""
        n = len(values)
        positive = float(values[values > 0].sum())
        if positive <= 0:
            return np.zeros(n, dtype=bool)
        scale = self._resolution / positive
        v = np.rint(values * scale).astype(np.int64)
        source, sink = n, n + 1
        pos = np.flatnonzero(v > 0)
        neg = np.flatnonzero(v < 0)
        infinite = min(int(v[v > 0].sum()) + 1, INT_LIMIT)
        child, parent = arcs
        rows = np.concatenate([np.full(pos.size, source), neg, child])
        cols = np.concatenate([pos, np.full(neg.size, sink), parent])
        caps = np.concatenate([v[pos], -v[neg], np.full(child.size, infinite)])
        graph = coo_matrix((caps.astype(np.int32), (rows, cols)), shape=(n + 2, n + 2)).tocsr()
        graph.sum_duplicates()
        flow = maximum_flow(graph, source, sink).flow
        residual = csr_matrix(graph - flow)
        residual.data = np.where(residual.data > 0, 1, 0).astype(np.int32)
        residual.eliminate_zeros()
        reached = breadth_first_order(residual, source, directed=True, return_predecessors=False)
        selected = np.zeros(n + 2, dtype=bool)
        selected[reached] = True
        return selected[:n]
