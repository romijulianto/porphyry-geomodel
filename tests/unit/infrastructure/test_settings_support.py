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
