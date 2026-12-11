"""Use case: export constraint layers in the mine grid, read each file back (AC88)."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from porphyry_geomodel.domain.constraint_layers import (
    ConstraintLayer,
    SourceLayer,
    Terrain,
    compare_to_source,
    to_mine_grid,
)
from porphyry_geomodel.domain.crs import MineGridTransform


class ConstraintSource(Protocol):
    """Loads the constraint layers on SRGI2013 / UTM 50S."""

    def load(self) -> list[SourceLayer]:
        """Permit, overlays and targets as polygon rings."""
        ...


class ConstraintExporter(Protocol):
    """One exchange format for the constraint layers."""

    format_name: str

    def export(self, layers: Sequence[ConstraintLayer], directory: Path) -> list[Path]:
        """Write the layers; returns the files."""
        ...

    def read_back(self, directory: Path) -> list[ConstraintLayer]:
        """Read the layers back from the files of ``directory``."""
        ...


@dataclass(frozen=True)
class ConstraintResult:
    """One format: files and how well the layers came back."""

    format_name: str
    files: tuple[Path, ...]
    horizontal_error_m: float  # read-back to UTM against the source ring
    vertical_error_m: float  # read-back Z against the written Z
    n_layers: int
    n_features: int
    reader: str  # which reader did the read-back check

    def passed(self, tolerance_m: float) -> bool:
        """True when both errors are within the tolerance."""
        return max(self.horizontal_error_m, self.vertical_error_m) <= tolerance_m


class ExportConstraints:
    """Transform the layers to the mine grid, write every format, read each one back."""

    def __init__(
        self,
        source: ConstraintSource,
        terrain: Terrain,
        transform: MineGridTransform,
        exporters: Sequence[ConstraintExporter],
        directory: Path,
        mine_grid_ref: dict[str, object],
        readers: dict[str, str],
    ) -> None:
        """Wire the source, DTM, transformation, formats and the sidecar reference."""
        self._source, self._terrain, self._transform = source, terrain, transform
        self._exporters, self._dir = list(exporters), directory
        self._ref, self._readers = mine_grid_ref, readers

    def execute(self) -> tuple[list[ConstraintResult], list[ConstraintLayer]]:
        """Export and verify; returns the results and the layers in the mine grid."""
        source = [layer for layer in self._source.load() if layer.features]
        layers = to_mine_grid(source, self._transform, self._terrain)
        results = []
        for exporter in self._exporters:
            folder = self._dir / exporter.format_name
            files = exporter.export(layers, folder)
            back = exporter.read_back(folder)
            h, v = compare_to_source(source, back, layers, self._transform)
            results.append(
                ConstraintResult(
                    exporter.format_name,
                    tuple(files),
                    h,
                    v,
                    len(layers),
                    sum(len(layer.features) for layer in layers),
                    self._readers.get(exporter.format_name, "this repository's own reader"),
                )
            )
        self._write_sidecar(layers, results)
        return results, layers

    def _write_sidecar(
        self, layers: Sequence[ConstraintLayer], results: Sequence[ConstraintResult]
    ) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "description": "Constraint layers in the local mine grid (X, Y, RL); synthetic, "
            "fictional. Closed 3D polylines draped on the project DTM.",
            "mine_grid_definition": self._ref,
            "source_crs": "SRGI2013 / UTM zone 50S (EPSG:9490)",
            "z": "RL of the DTM at each vertex (RL = elevation + rl_offset)",
            "layers": [
                {
                    "name": layer.name,
                    "title": layer.title,
                    "source": layer.source,
                    "features": [
                        {"id": f.feature_id, "label": f.label, "n_vertices": len(f.xyz)}
                        for f in layer.features
                    ],
                }
                for layer in layers
            ],
            "formats": [
                {
                    "format": r.format_name,
                    "files": [p.name for p in r.files],
                    "read_back_by": r.reader,
                    "horizontal_error_m": r.horizontal_error_m,
                    "vertical_error_m": r.vertical_error_m,
                }
                for r in results
            ],
        }
        (self._dir / "constraints.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
