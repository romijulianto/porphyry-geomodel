"""The GemPy adapter splits air and rock on the DTM it is given (spec 005 AC84)."""

import numpy as np

from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, StructuralInputs
from porphyry_geomodel.domain.topography import TopographyGrid
from porphyry_geomodel.infrastructure.modelling.gempy_modeller import GempyModeller


def dtm(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return 1400.0 + 0.2 * x - 0.1 * y


def _inputs(topography: TopographyGrid | None) -> StructuralInputs:
    # Collars 50 m above the DTM: a collar interpolation would put the ground 50 m too high.
    xy = np.array([[50.0, 50.0], [250.0, 50.0], [50.0, 250.0], [250.0, 250.0], [150.0, 150.0]])
    collars = np.column_stack([xy, dtm(xy[:, 0], xy[:, 1]) + 50.0])
    return StructuralInputs(
        extent=(0.0, 300.0, 0.0, 300.0, 1200.0, 1500.0),
        host=None,
        stock=None,
        dyke_lower=None,
        dyke_upper=None,
        collars=collars,
        topography=topography,
    )


def test_model_topography_is_the_dtm_and_blocks_above_it_are_air() -> None:
    grid = TopographyGrid.sample(dtm, (0.0, 300.0, 0.0, 300.0), 10.0)
    model = GempyModeller().build(_inputs(grid))
    xy = np.array([[12.0, 37.0], [150.0, 150.0], [281.0, 222.0]])
    np.testing.assert_allclose(model.topography_at(xy), dtm(xy[:, 0], xy[:, 1]), atol=1e-6)
    ground = dtm(xy[:, 0], xy[:, 1])
    above = np.column_stack([xy, ground + 5.0])
    below = np.column_stack([xy, ground - 5.0])
    assert (model.lithology_at(above) == AIR).all()
    assert (model.weathering_at(above) == AIR).all()
    assert (model.lithology_at(below) == LITHOLOGY_CODES.index("AND")).all()
    assert (model.weathering_at(below) != AIR).all()


def test_block_grid_is_air_exactly_above_the_dtm() -> None:
    grid = TopographyGrid.sample(dtm, (0.0, 300.0, 0.0, 300.0), 10.0)
    model = GempyModeller().build(_inputs(grid))
    d = BlockModelDefinition(0.0, 0.0, 1300.0, 20.0, 20.0, 10.0, 15, 15, 25)
    lith = model.lithology_on_grid(d)
    c = d.centroids()
    expected_air = c[:, 2] > dtm(c[:, 0], c[:, 1])
    np.testing.assert_array_equal(lith == AIR, expected_air)


def test_without_a_dtm_the_collars_still_define_the_ground() -> None:
    model = GempyModeller().build(_inputs(None))
    centre = np.array([[150.0, 150.0]])
    assert model.topography_at(centre)[0] > dtm(centre[:, 0], centre[:, 1])[0] + 25.0
