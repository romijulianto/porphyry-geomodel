"""``ProjGeoid``: geoid undulation through PROJ from a GeoTIFF grid (EGM2008 by default).

PROJ silently falls back to a ballpark (zero) vertical shift when the grid is missing. This
adapter refuses ballpark operations, so a missing grid is an error and never N = 0.
"""

from pathlib import Path

import pyproj
from pyproj import CRS
from pyproj.transformer import Transformer, TransformerGroup

from porphyry_geomodel.application.geodesy_ports import GeoidValue

GEOGRAPHIC_3D_WGS84 = 4979
EGM2008_HEIGHT = 3855


class GeoidGridMissingError(RuntimeError):
    """No grid-based operation to the vertical CRS is available."""


class ProjGeoid:
    """Adapter implementing the ``GeoidModel`` port."""

    def __init__(
        self,
        grid_dir: Path | None,
        vertical_epsg: int = EGM2008_HEIGHT,
        source_crs_epsg: int = GEOGRAPHIC_3D_WGS84,
    ) -> None:
        """``grid_dir`` is added to the PROJ search path; the grid is named in the EPSG record."""
        if grid_dir is not None:
            data_dir = str(grid_dir.resolve())
            if data_dir not in pyproj.datadir.get_data_dir().split(";" if ";" in data_dir else ":"):
                pyproj.datadir.append_data_dir(data_dir)
        group = TransformerGroup(
            source_crs_epsg, vertical_epsg, always_xy=True, allow_ballpark=False
        )
        if not group.transformers:
            missing = ", ".join(u.name for u in group.unavailable_operations) or "none listed"
            raise GeoidGridMissingError(
                f"no grid operation EPSG:{source_crs_epsg} -> EPSG:{vertical_epsg}; "
                f"grid missing for: {missing}"
            )
        self._t: Transformer = group.transformers[0]
        self._vertical = vertical_epsg
        self._name = CRS.from_epsg(vertical_epsg).name
        accuracy = float(self._t.accuracy)
        self._accuracy = accuracy if accuracy >= 0.0 else None
        self._source = (self._t.description or "").replace(
            " (with axis order normalized for visualization)", ""
        )

    def undulation(self, lon: float, lat: float) -> GeoidValue:
        """``N`` = ellipsoidal height of the geoid surface; ``H = h - N`` at ``h = 0`` gives ``-N``."""
        _, _, h_ortho = self._t.transform(lon, lat, 0.0)
        return GeoidValue(
            model=self._name,
            vertical_epsg=self._vertical,
            undulation_m=-float(h_ortho),
            accuracy_m=self._accuracy,
            source=self._source,
        )
