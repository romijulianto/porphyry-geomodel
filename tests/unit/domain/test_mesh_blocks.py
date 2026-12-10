"""Surface meshes, block models and trace sampling."""

import numpy as np

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel, domain_name
from porphyry_geomodel.domain.desurvey import desurvey
from porphyry_geomodel.domain.interchange import sample_trace
from porphyry_geomodel.domain.mesh import SurfaceMesh, grid_mesh
from porphyry_geomodel.domain.structural import AIR


def test_grid_mesh_of_a_flat_square_has_the_right_area_and_bounds() -> None:
    mesh = grid_mesh(
        "flat", np.array([0.0, 10.0, 20.0]), np.array([0.0, 10.0]), np.full((2, 3), 5.0)
    )
    assert mesh.n_vertices == 6
    assert mesh.n_faces == 4
    assert mesh.area() == 200.0
    assert mesh.bounds().tolist() == [[0.0, 0.0, 5.0], [20.0, 10.0, 5.0]]


def test_select_faces_drops_unused_vertices() -> None:
    mesh = grid_mesh("flat", np.array([0.0, 10.0, 20.0]), np.array([0.0, 10.0]), np.zeros((2, 3)))
    half = mesh.select_faces(mesh.face_centroids()[:, 0] < 10.0)
    assert half.n_faces == 2
    assert half.n_vertices == 4
    assert half.area() == 100.0


def test_surface_mesh_rejects_bad_faces() -> None:
    try:
        SurfaceMesh("bad", np.zeros((3, 3)), np.array([[0, 1, 5]]))
    except ValueError:
        return
    raise AssertionError("faces pointing past the vertices must be rejected")


def _blocks() -> BlockModel:
    d = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 2, 2, 2)
    lith = np.array([2, 0, 3, 1, 0, 0, AIR, AIR], dtype=np.int8)
    weath = np.array([3, 1, 2, 0, 3, 3, AIR, AIR], dtype=np.int8)
    return BlockModel(d, lith, weath)


def test_block_model_codes_domains_and_volumes() -> None:
    m = _blocks()
    assert m.in_ground.tolist() == [True] * 6 + [False] * 2
    assert m.domain_code.tolist() == [11, 1, 14, 4, 3, 3, -1, -1]
    assert m.volume_by_lithology() == {"AND": 3000.0, "VCL": 1000.0, "POR": 1000.0, "DYK": 1000.0}
    assert domain_name(2, 3) == "POR-HYP"
    assert domain_name(AIR, 0) == "AIR"


def test_block_table_lists_only_ground_blocks_with_centroids() -> None:
    table = _blocks().table()
    assert len(table["xc"]) == 6
    assert table["xc"][0] == 5.0
    assert table["lith"][0] == "POR"
    assert table["weath"][0] == "HYP"
    assert {"dx", "dy", "dz", "domain_code"} <= set(table)


def test_block_model_rejects_wrong_code_length() -> None:
    d = BlockModelDefinition(0.0, 0.0, 0.0, 10.0, 10.0, 10.0, 2, 2, 2)
    try:
        BlockModel(d, np.zeros(3, dtype=np.int8), np.zeros(8, dtype=np.int8))
    except ValueError:
        return
    raise AssertionError("code arrays of the wrong length must be rejected")


def test_sample_trace_includes_collar_and_bottom() -> None:
    trace = desurvey((100.0, 200.0, 1400.0), [0.0], [90.0], [-90.0])
    t = sample_trace("H1", trace, 25.0, step=10.0)
    assert t.depths.tolist() == [0.0, 10.0, 20.0, 25.0]
    assert np.allclose(t.xyz[0], [100.0, 200.0, 1400.0])
    assert np.allclose(t.xyz[-1], [100.0, 200.0, 1375.0])
