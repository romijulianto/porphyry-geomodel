"""Checks of the written files by readers other than this repository's own.

The self round trip (writer -> own reader) cannot catch a file that only this package understands.
These checks use independent implementations that are already installed:

* ``ezdxf`` auditor on the DXF (structure, handles, references);
* GDAL/OGR, reached through ``pyogrio`` (a dependency of geopandas), reading the DXF: the polyline
  traces and the 3DFACE triangles must come back as line and polygon features with their layers;
* the ``omf`` package re-reading the saved ``.omf`` file and running its own ``validate``.

None of these is a commercial package: passing them says the files are well formed for open
readers, not that Leapfrog, Micromine, Datamine or Surpac will import them.
"""

import warnings
from dataclasses import dataclass
from pathlib import Path

import pyogrio


@dataclass(frozen=True)
class OgrDxfSummary:
    """What GDAL/OGR found in a DXF file."""

    n_features: int
    n_lines: int
    n_polygons: int
    layers: dict[str, int]
    has_z: bool


def ogr_read_dxf(path: Path) -> OgrDxfSummary:
    """Read a DXF through GDAL/OGR (DXF driver) and count features by geometry type and layer."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # OGR notes the unclosed 3DFACE rings
        frame = pyogrio.read_dataframe(path, layer="entities")
    kinds = frame.geometry.geom_type.value_counts()
    return OgrDxfSummary(
        n_features=len(frame),
        n_lines=int(kinds.get("LineString", 0)),
        n_polygons=int(kinds.get("Polygon", 0)),
        layers={str(k): int(v) for k, v in frame["Layer"].value_counts().items()},
        has_z=bool(frame.geometry.has_z.all()),
    )


def omf_validate_file(path: Path) -> list[str]:
    """Re-read a saved ``.omf`` file with the ``omf`` package and validate the loaded project.

    Returns the problems found (empty when the project is valid).
    """
    import omf

    try:
        project = omf.OMFReader(str(path)).get_project()
        project.validate()
    except Exception as exc:  # the package raises several validation error types
        return [f"{type(exc).__name__}: {exc}"]
    return []
