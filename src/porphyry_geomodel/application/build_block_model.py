"""Use case: build the coded block model and the model surfaces."""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.build_geological_model import (
    BuildGeologicalModel,
    GeologicalModelResult,
)
from porphyry_geomodel.application.geomodel_ports import BlockModelStore, SurfaceExtractor
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.domain.structural import StructuralInputs


def block_definition(
    inputs: StructuralInputs, size: tuple[float, float, float], top_margin_m: float = 20.0
) -> BlockModelDefinition:
    """Grid covering the structural extent, origin snapped to multiples of the block size.

    The top is the highest collar or the highest point of the DTM over the extent, whichever is
    higher, plus ``top_margin_m`` (blocks above topography are coded air): the ground of the model
    is the DTM (spec 005 AC84), and a ridge above every collar must not be cut off.
    """
    xmin, xmax, ymin, ymax, zmin, _ = inputs.extent
    highest = float(inputs.collars[:, 2].max())
    if inputs.topography is not None:
        highest = max(highest, inputs.topography.max_rl)
    ztop = highest + top_margin_m
    dx, dy, dz = size
    x0, y0, z0 = (math.floor(v / s) * s for v, s in ((xmin, dx), (ymin, dy), (zmin, dz)))
    nx = math.ceil((xmax - x0) / dx)
    ny = math.ceil((ymax - y0) / dy)
    nz = math.ceil((ztop - z0) / dz)
    return BlockModelDefinition(x0, y0, z0, dx, dy, dz, nx, ny, nz)


@dataclass(frozen=True)
class BlockModelResult:
    """The block model, the surfaces of the geological model and the files written."""

    blocks: BlockModel
    surfaces: tuple[SurfaceMesh, ...]
    geology: GeologicalModelResult
    files: tuple[Path, ...]


class BuildBlockModel:
    """Code every parent block with lithology, weathering and estimation domain."""

    def __init__(
        self,
        builder: BuildGeologicalModel,
        size: tuple[float, float, float],
        extractor: SurfaceExtractor,
        store: BlockModelStore,
    ) -> None:
        """Wire the model builder, the block size, the surface extractor and the store."""
        self._builder = builder
        self._size = size
        self._extractor = extractor
        self._store = store

    def execute(self) -> BlockModelResult:
        """Fit the model, evaluate it on the grid and persist blocks and surfaces."""
        geology = self._builder.execute(validate=False)
        definition = block_definition(geology.inputs, self._size)
        model = geology.model
        lith = model.lithology_on_grid(definition)
        centroids = definition.centroids()
        weath = model.weathering_at(centroids)
        weath = np.where(lith < 0, np.int8(-1), weath).astype(np.int8)
        blocks = BlockModel(definition, lith, weath)
        surfaces = self._extractor.extract(model, definition, geology.inputs)
        files = self._store.save(blocks, surfaces)
        return BlockModelResult(blocks, surfaces, geology, tuple(files))
