"""Heights, geoid separation, elevation factor and the ground-versus-grid scale."""

import pytest

from porphyry_geomodel.domain.vertical import (
    combined_scale_factor,
    elevation_factor,
    ellipsoidal_to_orthometric,
    ground_to_grid_effect_m,
    orthometric_to_ellipsoidal,
)


def test_height_relation_h_equals_h_plus_n() -> None:
    assert orthometric_to_ellipsoidal(444.0, 47.667) == pytest.approx(491.667)
    assert ellipsoidal_to_orthometric(491.667, 47.667) == pytest.approx(444.0)


def test_elevation_factor_is_below_one_above_the_ellipsoid() -> None:
    f = elevation_factor(491.667, 6_356_803.58)
    assert f == pytest.approx(0.99992266, abs=1e-8)
    assert elevation_factor(0.0, 6_356_803.58) == 1.0
    assert elevation_factor(-100.0, 6_356_803.58) > 1.0


def test_combined_factor_is_the_product() -> None:
    assert combined_scale_factor(1.000254893, 0.99992266) == pytest.approx(1.00017753, abs=1e-8)


def test_ground_to_grid_effect_per_km() -> None:
    # grid = ground x combined: a 1 km ground line is 17.75 cm longer on the UTM grid
    assert ground_to_grid_effect_m(1.00017753, 1000.0) == pytest.approx(0.17753)
    assert ground_to_grid_effect_m(0.9996, 1000.0) == pytest.approx(-0.4)


def test_elevation_factor_rejects_nonsense_radius() -> None:
    with pytest.raises(ValueError, match="radius"):
        elevation_factor(100.0, 0.0)
