"""ADR-0026: the intercept-support rule of the classification is configured and checked."""

import pytest
from pydantic import ValidationError

from porphyry_geomodel.interfaces.estimation_settings import EstimationSettings, ResourceSettings


def test_the_support_rule_reaches_the_resource_parameters() -> None:
    r = ResourceSettings(support_max_distance_m=30.0, support_domains=("POR_HYP", "HALO_PROX"))
    params = EstimationSettings(resource=r).resource_params()
    assert params.support_max_distance_m == 30.0
    assert params.support_domains == ("POR_HYP", "HALO_PROX")
    default = ResourceSettings()
    assert default.support_max_distance_m == 45.0  # half the 90 m nominal drill spacing
    assert default.support_domains == ("POR_HYP",)


def test_an_unknown_support_domain_is_refused() -> None:
    with pytest.raises(ValidationError, match="POR_HYPO"):
        ResourceSettings(support_domains=("POR_HYPO",))


def test_the_classification_rule_reaches_the_resource_parameters() -> None:
    """Spec 005 AC95: the range, efficiency and slope thresholds are settings."""
    rules = EstimationSettings().resource_params().rules
    assert rules.indicated_min_holes == 2
    assert rules.indicated_max_range_ratio == 1.0
    assert rules.indicated_min_efficiency == 0.30
    assert rules.indicated_min_slope == 0.60
    assert rules.inferred_min_holes == 2
    assert rules.inferred_max_nearest_m == 90.0
    assert rules.single_structure_fraction == pytest.approx(2.0 / 3.0)
    assert rules.measured_max_range_ratio == 0.0
    r = ResourceSettings(
        indicated_min_efficiency=0.4, indicated_max_range_ratio=0.8, inferred_max_nearest_m=60.0
    )
    custom = EstimationSettings(resource=r).resource_params().rules
    assert custom.indicated_min_efficiency == 0.4
    assert custom.indicated_max_range_ratio == 0.8
    assert custom.inferred_max_nearest_m == 60.0


def test_the_former_distance_keys_are_refused() -> None:
    """The mean hole distance no longer classifies: an old config fails loudly."""
    with pytest.raises(ValidationError):
        ResourceSettings.model_validate({"indicated_max_distance_m": 70.0})
