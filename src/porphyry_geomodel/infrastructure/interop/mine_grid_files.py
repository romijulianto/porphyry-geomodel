"""Write the mine-grid definition files and the reference that interop sidecars carry (AC90).

``mine_grid.json`` (parameters, standard errors, control points, residuals, the strings below),
``mine_grid.wkt`` (WKT2 engineering CRS) and ``mine_grid.proj`` (the PROJ pipeline, one line).
All three are a pure function of the configuration, so a re-run rewrites identical bytes.
"""

import hashlib
import json
from pathlib import Path

from porphyry_geomodel.domain.mine_grid_definition import SCHEMA, MineGridDefinition

JSON_NAME = "mine_grid.json"
WKT_NAME = "mine_grid.wkt"
PROJ_NAME = "mine_grid.proj"


def write_definition(definition: MineGridDefinition, directory: Path) -> list[Path]:
    """Write the three definition files into ``directory`` (created if missing)."""
    directory.mkdir(parents=True, exist_ok=True)
    files = {
        JSON_NAME: json.dumps(definition.to_dict(), indent=2) + "\n",
        WKT_NAME: definition.wkt2() + "\n",
        PROJ_NAME: definition.proj_pipeline() + "\n",
    }
    paths = []
    for name, text in files.items():
        path = directory / name
        path.write_text(text, encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def definition_reference(definition: MineGridDefinition, relative_file: str) -> dict[str, object]:
    """What every interop sidecar says about the grid it is written in.

    ``relative_file`` is the path of ``mine_grid.json`` seen from the sidecar. The hash lets a
    reader check that the definition next to the file is the one the file was written with.
    """
    text = json.dumps(definition.to_dict(), indent=2) + "\n"
    return {
        "name": definition.name,
        "schema": SCHEMA,
        "file": relative_file,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "wkt2_file": relative_file.replace(JSON_NAME, WKT_NAME),
        "proj_pipeline_file": relative_file.replace(JSON_NAME, PROJ_NAME),
        "source_crs": f"EPSG:{definition.utm_epsg}",
    }
