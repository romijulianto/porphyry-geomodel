"""The numpy point-to-triangle distance that the PostGIS distance test relies on."""

import numpy as np
import pytest

from tests.integration.gis.oracles import distance_to_surface, point_triangle_distance

A, B, C = np.array([0.0, 0.0, 0.0]), np.array([4.0, 0.0, 0.0]), np.array([0.0, 4.0, 0.0])


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((1.0, 1.0, 3.0), 3.0),  # above the face
        ((1.0, 1.0, -2.0), 2.0),  # below the face
        ((-3.0, -4.0, 0.0), 5.0),  # nearest the vertex A
        ((6.0, -3.0, 0.0), np.hypot(2.0, 3.0)),  # nearest the vertex B
        ((2.0, -2.0, 0.0), 2.0),  # nearest the edge AB
        ((3.0, 3.0, 0.0), np.sqrt(2.0)),  # nearest the hypotenuse BC
        ((2.0, 2.0, 0.0), 0.0),  # on the hypotenuse
    ],
)
def test_point_triangle_distance(point: tuple[float, float, float], expected: float) -> None:
    assert point_triangle_distance(np.array(point), A, B, C) == pytest.approx(expected, abs=1e-9)


def test_distance_to_surface_takes_the_nearest_triangle() -> None:
    far = np.array([[10.0, 10.0, 10.0], [14.0, 10.0, 10.0], [10.0, 14.0, 10.0]])
    tris = np.stack([np.stack([A, B, C]), far])
    assert distance_to_surface(np.array([1.0, 1.0, 1.0]), tris) == pytest.approx(1.0)
