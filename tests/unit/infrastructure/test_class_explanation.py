"""Why Inferred grades above Indicated: the report names the cause the profiles show (AC69, AC95)."""

import numpy as np

from porphyry_geomodel.application.estimation_models import (
    ClassProfile,
    ResourceParams,
    ResourceResult,
)
from porphyry_geomodel.infrastructure.estimation.writers import _class_explanation


def result(*profiles: ClassProfile) -> ResourceResult:
    empty = np.zeros(0)
    return ResourceResult(
        (), empty, empty, empty, empty, 0.0, 0.0, {}, ResourceParams(),
        class_profiles=profiles, below_data_limit_m=45.0,
    )  # fmt: skip


def test_low_efficiency_close_to_the_holes_is_named_and_depth_is_not_blamed() -> None:
    """Spec 005 AC95: stock blocks as close to the composites as Indicated ones but with a low
    kriging efficiency are Inferred; the text says so and does not invoke projection below the
    drilling when the Inferred blocks are not below it."""
    ind = ClassProfile("Indicated", 48e6, 0.23, 0.41, 1226.0, 0.0, 42.0, 22.0, 0.59)
    inf = ClassProfile("Inferred", 9.1e6, 0.36, 0.99, 1136.0, 0.0, 49.0, 28.0, 0.14)
    text = " ".join(_class_explanation(result(ind, inf)))
    assert "**Inferred grades above Indicated**" in text
    assert "carry a lower kriging efficiency (0.14 against 0.59)" in text
    assert "carried up to 45 m below" not in text


def test_projection_below_the_drilling_is_named_when_inferred_sits_below_it() -> None:
    ind = ClassProfile("Indicated", 50e6, 0.25, 0.5, 1213.0, 0.0, 42.0, 20.0, 0.60)
    inf = ClassProfile("Inferred", 9.0e6, 0.30, 0.8, 1100.0, 12.0, 78.0, 70.0, 0.55)
    text = " ".join(_class_explanation(result(ind, inf)))
    assert "carried up to 45 m below" in text
    assert "lower kriging efficiency" not in text


def test_the_disclaimer_names_the_rule_the_classes_follow() -> None:
    """ADR-0031: the classes no longer follow a drill-spacing rule; the labels stay."""
    from porphyry_geomodel.infrastructure.estimation.writers import DISCLAIMER

    assert "drill-spacing" not in DISCLAIMER
    assert "variogram range and kriging efficiency" in DISCLAIMER
    assert "JORC Code (2012) or the KCMI Code (2017)" in DISCLAIMER
    assert "no Competent Person" in DISCLAIMER
