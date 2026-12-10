"""glTF export of the 3D scene for the web viewer (PyVista ``Plotter.export_gltf``, no trame).

One ``.gltf`` file per layer (so the viewer can toggle layers) plus ``scene.json`` with the
layer table, the Cu colour ramp and the scene centre. Meshes are decimated and re-centred on the
scene centre so float32 coordinates stay precise. VTK writes a y-up glTF (it rotates the mine grid
z-up frame itself), so three.js needs no extra rotation. Materials are replaced in the viewer
(opacity, double sides), the exporter only has to deliver geometry and vertex colours.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import numpy as np
import pyvista as pv
from numpy.typing import NDArray

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.infrastructure.viz import scene

MAX_SURFACE_FACES = 6000
MAX_SHELL_FACES = 12000
TUBE_RADIUS_M = 2.5
TRACE_STEP = 2  # keep every n-th trace vertex (the exported trace step is 10 m)


@dataclass(frozen=True)
class LayerSpec:
    """How one layer looks in the viewer."""

    layer_id: str
    label: str
    colour: str
    opacity: float
    visible: bool


SURFACE_LAYERS: tuple[tuple[LayerSpec, tuple[str, ...]], ...] = (
    (LayerSpec("topography", "Topography", "#9bb08f", 0.35, True), ("topography",)),
    (LayerSpec("stock", "Diorite porphyry stock", "#c0392b", 0.7, True), ("stock_contact",)),
    (
        LayerSpec("dyke", "Late barren dyke", "#1f3a93", 0.6, True),
        ("dyke_wall_lower", "dyke_wall_upper"),
    ),
    (LayerSpec("base_lch", "Base of leached cap", "#e67e22", 0.45, False), ("base_lch",)),
    (LayerSpec("base_oxd", "Base of oxide", "#f4d03f", 0.45, False), ("base_oxd",)),
    (LayerSpec("base_sup", "Base of supergene", "#16a085", 0.45, False), ("base_sup",)),
)
SHELL = LayerSpec("cu_shell", "Cu grade shell", "#ff8c00", 0.55, True)
HOLES = LayerSpec("drillholes", "Drillholes (Cu %)", "#ffffff", 1.0, True)


def _decimated(mesh: pv.PolyData, max_faces: int) -> pv.PolyData:
    tri = mesh.triangulate().clean()
    if tri.n_cells > max_faces:
        tri = tri.decimate(1.0 - max_faces / tri.n_cells)
    return tri


def _export(mesh: pv.PolyData, colour: str | None, path: Path) -> None:
    plotter = pv.Plotter(off_screen=True)
    if colour is None:
        plotter.add_mesh(mesh, scalars="rgb", rgb=True)
    else:
        plotter.add_mesh(mesh, color=colour)
    plotter.export_gltf(str(path))
    plotter.close()


def _ramp_hex(cmap: str, n: int = 5) -> list[str]:
    cm = matplotlib.colormaps[cmap]
    return [matplotlib.colors.to_hex(cm(i / (n - 1))) for i in range(n)]


def cu_shell(bundle: InteropBundle, level_pct: float) -> pv.PolyData | None:
    """Iso-surface of the kriged Cu at ``level_pct`` (smoothed, decimated), or ``None``."""
    blocks = bundle.blocks
    if blocks is None or "cu_ok" not in blocks.extra:
        return None
    grid = scene.block_grid(blocks)
    cu = np.nan_to_num(blocks.extra["cu_ok"], nan=0.0)
    cu[~blocks.in_ground] = 0.0
    grid.cell_data["cu"] = cu
    shell = grid.cell_data_to_point_data().contour([level_pct], scalars="cu")
    if shell.n_cells == 0:
        return None
    return _decimated(shell.smooth(n_iter=30, relaxation_factor=0.1), MAX_SHELL_FACES)


def drillhole_tubes(bundle: InteropBundle, cu_max_pct: float) -> pv.PolyData | None:
    """Traces as thin tubes with a viridis colour per vertex from the Cu of the assay interval."""
    if not bundle.traces:
        return None
    thinned = [
        type(t)(t.hole_id, t.depths[idx], t.xyz[idx])
        for t in bundle.traces
        for idx in [np.unique(np.r_[np.arange(0, len(t.depths), TRACE_STEP), len(t.depths) - 1])]
    ]
    thin = InteropBundle(bundle.database, tuple(thinned))
    tubes = scene.traces_polydata(thin).tube(radius=TUBE_RADIUS_M, n_sides=4)
    cu = np.nan_to_num(np.asarray(tubes.point_data["Cu_pct"]), nan=-1.0)
    cm = matplotlib.colormaps["viridis"]
    rgb: NDArray[np.uint8] = (cm(np.clip(cu / cu_max_pct, 0.0, 1.0))[:, :3] * 255).astype(np.uint8)
    rgb[cu < 0] = (170, 170, 170)  # no assay
    tubes.point_data["rgb"] = rgb
    return tubes


def write_gltf_scene(
    bundle: InteropBundle,
    directory: Path,
    cu_max_pct: float = 1.0,
    shell_level_pct: float = 0.3,
) -> list[Path]:
    """Write ``gltf/<layer>.gltf`` and ``scene.json`` below ``directory``; return the files."""
    gltf_dir = directory / "gltf"
    gltf_dir.mkdir(parents=True, exist_ok=True)
    meshes: list[tuple[LayerSpec, pv.PolyData | None, str | None]] = []
    by_name = {s.name: s for s in bundle.surfaces}
    for spec, names in SURFACE_LAYERS:
        parts = [scene.polydata(by_name[n]) for n in names if n in by_name]
        if parts:
            merged = parts[0] if len(parts) == 1 else parts[0].merge(parts[1:])
            meshes.append((spec, _decimated(merged, MAX_SURFACE_FACES * len(parts)), spec.colour))
    shell = cu_shell(bundle, shell_level_pct)
    if shell is not None:
        meshes.append((SHELL, shell, SHELL.colour))
    tubes = drillhole_tubes(bundle, cu_max_pct)
    if tubes is not None:
        meshes.append((HOLES, tubes, None))
    lo = np.min([m.bounds[0::2] for _, m, _ in meshes if m is not None], axis=0)
    hi = np.max([m.bounds[1::2] for _, m, _ in meshes if m is not None], axis=0)
    centre = (lo + hi) / 2.0
    files: list[Path] = []
    table = []
    for spec, mesh, colour in meshes:
        if mesh is None:
            continue
        path = gltf_dir / f"{spec.layer_id}.gltf"
        _export(mesh.translate(-centre, inplace=False), colour, path)
        files.append(path)
        table.append(
            {
                "id": spec.layer_id,
                "label": spec.label,
                "file": f"gltf/{spec.layer_id}.gltf",
                "colour": spec.colour,
                "opacity": spec.opacity,
                "visible": spec.visible,
                "kind": "lines" if spec is HOLES else "surface",
                "size_bytes": path.stat().st_size,
            }
        )
    meta = {
        "project": bundle.project,
        "synthetic": True,
        "crs": "local mine grid (metres); RL = elevation + 1000 m; glTF y-up",
        "centre_mine_grid": [round(float(v), 1) for v in centre],
        "extent_m": [round(float(v), 1) for v in hi - lo],
        "cu_max_pct": cu_max_pct,
        "shell_level_pct": shell_level_pct,
        "cu_ramp": _ramp_hex("viridis"),
        "layers": table,
    }
    out = directory / "scene.json"
    out.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    return [*files, out]
