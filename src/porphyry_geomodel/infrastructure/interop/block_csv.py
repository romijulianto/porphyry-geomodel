"""Block model CSV: one row per in-ground block, centroid and size (not verified in any package).

Columns: ``xc,yc,zc,dx,dy,dz,lith,weath,lith_code,weath_code,domain_code``, followed by the grade
and classification attributes of the estimation step when the model carries them (``cu_ok``,
``au_ok``, ``cu_kvar``, ``class_code``, ...; empty where a block was not estimated).
Centroid + size is the layout intended for the "regular/sub-blocked model from CSV" imports of
Leapfrog, Micromine, Datamine and Surpac (centroid columns and parent block size); it has not been
tried in those packages. The grid is axis-aligned in the mine grid (rotation 0) and the origin is the lower corner.

A CSV carries no grid definition, so ``<project>_blocks.json`` is written beside it: origin (lower
corner of the grid), rotation, parent block size, sub-block size, grid shape, the code definitions
of ``lith_code`` / ``weath_code`` / ``domain_code`` and the coordinate system. An importer that
asks for them can read them there. An ungraded model is a regular grid (not sub-blocked). A graded
model was estimated once per parent cell and domain (ADR-0009): its rows are the sub-blocks, each
carrying the estimate of its parent cell in its own domain, and the sidecar says so.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, WEATHERING_CODES
from porphyry_geomodel.infrastructure.interop.common import DECIMALS, bundle_of, safe_name

COLUMNS = [
    "xc",
    "yc",
    "zc",
    "dx",
    "dy",
    "dz",
    "lith",
    "weath",
    "lith_code",
    "weath_code",
    "domain_code",
]


def write_block_csv(model: BlockModel, path: Path) -> None:
    """Write the in-ground blocks."""
    pd.DataFrame(model.table()).to_csv(
        path, index=False, float_format=f"%.{DECIMALS}f", lineterminator="\n"
    )


def block_metadata(
    model: BlockModel,
    csv_name: str,
    estimation_parent_m: tuple[float, float, float] | None = None,
    mine_grid_ref: dict[str, object] | None = None,
) -> dict[str, object]:
    """Grid definition and code tables that the CSV itself cannot express.

    ``estimation_parent_m`` is the parent cell of the estimate (``block_model.json``); it applies
    only to a model that carries the estimate columns. ``mine_grid_ref`` points at the published
    mine-grid definition (AC90); it is added as ``mine_grid_definition`` when given.
    """
    d = model.definition
    size = [d.dx, d.dy, d.dz]
    graded = estimation_parent_m is not None and "cu_ok" in model.extra
    support: dict[str, object] = {
        "parent_block_size_xyz": size,
        "sub_block_size_xyz": None,
        "sub_blocked": False,
    }
    if graded and estimation_parent_m is not None:
        support = {
            "parent_block_size_xyz": list(estimation_parent_m),
            "sub_block_size_xyz": size,
            "sub_blocked": True,
            "estimation_support": (
                "grades are estimated once per parent cell and estimation domain at parent "
                "support; every sub-block of that domain inside the parent inherits the "
                "estimate. The rows are the sub-blocks (ADR-0009)."
            ),
        }
    reference: dict[str, object] = {"mine_grid_definition": mine_grid_ref} if mine_grid_ref else {}
    return {
        "file": csv_name,
        **reference,
        "coordinate_system": "local mine grid (RL = elevation + 1000 m); synthetic, fictional",
        "origin_xyz_lower_corner": [d.x0, d.y0, d.z0],
        "rotation_deg": 0.0,
        **support,
        "grid_shape_nxnynz": [d.nx, d.ny, d.nz],
        "centroid_columns": ["xc", "yc", "zc"],
        "size_columns": ["dx", "dy", "dz"],
        "air_blocks": "omitted: only in-ground blocks are rows",
        "codes": {
            "lith_code": dict(enumerate(LITHOLOGY_CODES)),
            "weath_code": dict(enumerate(WEATHERING_CODES)),
            "domain_code": f"lith_code * {len(WEATHERING_CODES)} + weath_code",
            "modelled_units": "PO2 and BRX are modelled as POR (see ADR-0014)",
        },
    }


def read_block_csv(path: Path, name: str = "bukit-hijau") -> BlockModel:
    """Rebuild the regular grid and its codes from a block CSV (air blocks become ``AIR``)."""
    df = pd.read_csv(path)
    dx, dy, dz = (float(df[c].iloc[0]) for c in ("dx", "dy", "dz"))
    mins = np.array([df["xc"].min(), df["yc"].min(), df["zc"].min()])
    maxs = np.array([df["xc"].max(), df["yc"].max(), df["zc"].max()])
    # the grid origin is a multiple of the block size in every project this tool writes
    x0, y0, z0 = (mins[0] - dx / 2, mins[1] - dy / 2, mins[2] - dz / 2)
    nx, ny, nz = (round((maxs[i] - mins[i]) / s) + 1 for i, s in enumerate((dx, dy, dz)))
    definition = BlockModelDefinition(x0, y0, z0, dx, dy, dz, nx, ny, nz)
    ix = np.rint((df["xc"] - mins[0]) / dx).astype(int)
    iy = np.rint((df["yc"] - mins[1]) / dy).astype(int)
    iz = np.rint((df["zc"] - mins[2]) / dz).astype(int)
    index = ix + nx * (iy + ny * iz)
    lith = np.full(definition.n_blocks, AIR, dtype=np.int8)
    weath = np.full(definition.n_blocks, AIR, dtype=np.int8)
    lith[index] = df["lith_code"].to_numpy(dtype=np.int8)
    weath[index] = df["weath_code"].to_numpy(dtype=np.int8)
    extra: dict[str, NDArray[np.float64]] = {}
    for column in df.columns:  # grade and classification attributes added by the estimation step
        if column not in COLUMNS:
            values = np.full(definition.n_blocks, np.nan)
            values[index] = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
            extra[column] = values
    return BlockModel(definition, lith, weath, name=name, extra=extra)


class BlockCsvExporter:
    """``InteropExporter`` for the block model CSV."""

    format_name = "block-csv"

    def __init__(
        self,
        estimation_parent_m: tuple[float, float, float] | None = None,
        mine_grid_ref: dict[str, object] | None = None,
    ) -> None:
        """``estimation_parent_m``: parent cell of the estimate, if the model was graded.

        ``mine_grid_ref``: reference to the published mine-grid definition (AC90).
        """
        self._parent = estimation_parent_m
        self._mine_grid_ref = mine_grid_ref

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``<project>_blocks.csv`` (nothing if the bundle has no block model)."""
        if bundle.blocks is None:
            return []
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{safe_name(bundle.project)}_blocks.csv"
        write_block_csv(bundle.blocks, path)
        sidecar = path.with_suffix(".json")
        sidecar.write_text(
            json.dumps(
                block_metadata(bundle.blocks, path.name, self._parent, self._mine_grid_ref),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return [path, sidecar]

    def read_back(self, directory: Path) -> InteropBundle:
        """Read the block CSV of the directory."""
        path = sorted(directory.glob("*_blocks.csv"))[0]
        return bundle_of(blocks=read_block_csv(path))
