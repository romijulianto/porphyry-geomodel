"""Resource figures are shown to three significant figures; the report says so."""

import pytest

from porphyry_geomodel.infrastructure.formatting import significant


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (63.27, "63.3"),
        (113.94, "114"),
        (1103.5, "1100"),
        (414.8, "415"),
        (0.4567, "0.457"),
        (4.54, "4.54"),
        (0.0, "0"),
        (float("nan"), "n/a"),
    ],
)
def test_three_significant_figures_without_scientific_notation(value: float, text: str) -> None:
    assert significant(value) == text
