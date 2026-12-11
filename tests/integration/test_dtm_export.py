"""The DTM in the mine grid: TIN and ASCII grid read back and sampled against the source (AC89)."""

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from matplotlib.tri import LinearTriInterpolator, Triangulation

from porphyry_geomodel.application.export_dtm import ExportDtm
from porphyry_geomodel.infrastructure.interop.dtm_files import AsciiGridExporter, tin_exporters
from porphyry_geomodel.infrastructure.synthetic.dtm import SyntheticDtm
from tests.conftest import small_config

EXTENT = (9300.0, 19300.0, 10700.0, 20700.0)
REF = {"name": "grid", "file": "../mine_grid/mine_grid.json"}


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory):
    directory = tmp_path_factory.mktemp("dtm")
    terrain = SyntheticDtm(small_config())
    use_case = ExportDtm(
        terrain, 10.0, 40.0, tin_exporters(), AsciiGridExporter(), directory, REF, {}, "synthetic"
    )
    return directory, terrain, use_case.execute(EXTENT)


def test_every_format_reads_back_to_the_source(run) -> None:
    _, _, export = run
    by_name = {r.format_name: r for r in export.results}
    assert set(by_name) == {"gocad-tsurf", "dxf", "omf", "ascii-grid"}
    for name in ("gocad-tsurf", "dxf", "omf"):
        assert by_name[name].max_error_m <= 1e-6, name
    # values are rounded to a millimetre (0.5 mm) and GDAL reads an ASCII grid as float32
    # (about 0.06 mm at RL 1000 m): 1 mm in all
    assert by_name["ascii-grid"].max_error_m <= 1e-3


def test_the_grid_covers_the_extent_and_the_tin_is_a_decimation_of_it(run) -> None:
    _, terrain, export = run
    g, mesh, d = export.grid, export.mesh, export.decimation
    assert g.x0 <= EXTENT[0]
    assert g.y0 <= EXTENT[1]
    assert g.x0 + 10.0 * (g.nx - 1) >= EXTENT[2]
    assert g.y0 + 10.0 * (g.ny - 1) >= EXTENT[3]
    x, y = g.node_xy()
    assert np.allclose(g.rl, terrain(x, y))
    assert d.stride == 4
    assert d.tin_spacing_m == 40.0
    assert d.n_tin_vertices == mesh.n_vertices < d.n_source_nodes
    assert d.n_triangles == mesh.n_faces == 2 * ((g.nx - 1) // 4) * ((g.ny - 1) // 4)
    # TIN vertices are source nodes, so the TIN is exact there
    assert np.allclose(mesh.vertices[:, 2], terrain(mesh.vertices[:, 0], mesh.vertices[:, 1]))


@pytest.mark.parametrize("fmt", ["gocad-tsurf", "dxf", "omf"])
def test_elevations_sampled_from_the_files_match_the_source_dtm(run, fmt: str) -> None:
    directory, terrain, export = run
    exporter = next(e for e in tin_exporters() if e.format_name == fmt)
    mesh = exporter.read_back(directory / fmt)
    interp = LinearTriInterpolator(
        Triangulation(mesh.vertices[:, 0], mesh.vertices[:, 1], mesh.faces), mesh.vertices[:, 2]
    )
    # at the source grid nodes the file TIN differs from the DTM by exactly the stated decimation
    x, y = export.grid.node_xy()
    dz = np.asarray(interp(x, y)) - terrain(x, y)
    assert float(np.abs(dz).max()) == pytest.approx(export.decimation.max_abs_dz_m, abs=1e-5)
    assert float(np.sqrt(np.mean(dz**2))) == pytest.approx(export.decimation.rms_dz_m, abs=1e-5)
    # between the nodes (random points) it stays within the stated maximum plus what the 10 m
    # grid itself leaves out
    rng = np.random.default_rng(7)
    px = rng.uniform(EXTENT[0], EXTENT[2], 600)
    py = rng.uniform(EXTENT[1], EXTENT[3], 600)
    err = np.abs(np.asarray(interp(px, py)) - terrain(px, py))
    assert float(err.max()) <= export.decimation.max_abs_dz_m + 0.3


def test_ascii_grid_is_read_by_gdal_and_sampled(run) -> None:
    directory, terrain, export = run
    with rasterio.open(directory / "ascii-grid" / "dtm.asc") as src:
        assert (src.width, src.height) == (export.grid.nx, export.grid.ny)
        assert src.res == (10.0, 10.0)
        rng = np.random.default_rng(3)
        px = rng.uniform(EXTENT[0], EXTENT[2], 200)
        py = rng.uniform(EXTENT[1], EXTENT[3], 200)
        values = np.array([v[0] for v in src.sample(zip(px, py, strict=True))])
    # GDAL returns the value of the cell holding the point: within half a cell of the DTM
    gradient = 0.5 * 10.0 * 1.0  # the terrain slopes by well under 1 m/m
    assert np.abs(values - terrain(px, py)).max() < gradient


def test_sidecars_state_the_grid_the_decimation_and_the_mine_grid(run) -> None:
    directory, _, export = run
    meta = json.loads((directory / "ascii-grid" / "dtm.asc.json").read_text(encoding="utf-8"))
    assert meta["mine_grid_definition"]["file"] == "../../mine_grid/mine_grid.json"
    assert meta["grid"]["registration"].startswith("values are at the cell centres")
    assert "RL" in meta["grid"]["value"]
    assert meta["tin_decimation"]["stride"] == 4
    top = json.loads((directory / "dtm.json").read_text(encoding="utf-8"))
    assert top["mine_grid_definition"]["file"] == "../mine_grid/mine_grid.json"
    assert f"{export.decimation.n_triangles} triangles" in top["tin_decimation"]["statement"]
    assert {f["format"] for f in top["formats"]} == {"gocad-tsurf", "dxf", "omf", "ascii-grid"}


def test_tin_spacing_must_be_a_whole_multiple_of_the_grid_spacing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="multiple"):
        ExportDtm(
            SyntheticDtm(small_config()), 10.0, 35.0, [], AsciiGridExporter(), tmp_path, REF, {}, ""
        )
