"""The package export never prints a negative zero (an angle of -0.00 reads as a sign error)."""

from porphyry_geomodel.infrastructure.estimation.variogram_export import _num


def test_a_negative_zero_prints_as_zero() -> None:
    assert _num(-0.0, 2) == "0.00"
    assert _num(-1e-9, 2) == "0.00"
    assert _num(-1e-9, 1) == "0.0"
    assert _num(-0.4) == "0"
    assert _num(-12.345, 2) == "-12.35"
