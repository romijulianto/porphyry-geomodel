"""``StockSurfaceSource`` reading a model surface written by the block model step (``.npz``)."""

from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.mesh import SurfaceMesh


class NpzStockSurface:
    """The named surface of ``<model_dir>/surfaces/<name>.npz`` (vertices in mine grid, RL)."""

    def __init__(self, model_dir: Path, name: str) -> None:
        """Read ``name`` below ``model_dir``."""
        self._path = model_dir / "surfaces" / f"{name}.npz"
        self._name = name

    def load(self) -> SurfaceMesh | None:
        """The mesh, or ``None`` when the model step has not been run."""
        if not self._path.exists():
            return None
        with np.load(self._path) as z:
            return SurfaceMesh(self._name, z["vertices"], z["faces"].astype(np.int64))
