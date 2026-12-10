"""BDL policy, capping, detection limits (AC6)."""

import math

import numpy as np
import pytest

from porphyry_geomodel.domain.drillhole import ValueFlag
from porphyry_geomodel.domain.grades import (
    DetectionLimits,
    apply_cap,
    cap_threshold,
    effective_grade,
)

DL = 0.005


@pytest.mark.parametrize(
    ("value", "flag", "expected"),
    [
        (0.5, ValueFlag.OK, 0.5),
        (0.005, ValueFlag.BELOW_DETECTION, DL / 2),
        (0.004, ValueFlag.OK, DL / 2),
        (0.005, ValueFlag.OK, DL / 2),
        (0.0051, ValueFlag.OK, 0.0051),
        (None, ValueFlag.SENTINEL, None),
        (None, ValueFlag.MISSING, None),
        (-99.0, ValueFlag.OK, None),
    ],
)
def test_bdl_policy_is_half_the_detection_limit(
    value: float | None, flag: ValueFlag, expected: float | None
) -> None:
    got = effective_grade(value, flag, DL)
    assert got == expected or (
        got is not None and expected is not None and math.isclose(got, expected)
    )


def test_detection_limits_defaults_follow_the_spec() -> None:
    limits = DetectionLimits()
    assert limits.cu_pct == 0.001
    assert limits.au_ppm == 0.005


def test_cap_threshold_is_the_requested_percentile() -> None:
    values = np.arange(1.0, 101.0)
    assert cap_threshold(values, 99.0) == pytest.approx(np.percentile(values, 99.0))


def test_cap_threshold_ignores_missing_and_validates_percentile() -> None:
    assert cap_threshold(np.array([1.0, np.nan, 3.0]), 100.0) == 3.0
    with pytest.raises(ValueError, match="percentile"):
        cap_threshold(np.array([1.0]), 101.0)
    assert math.isnan(cap_threshold(np.array([np.nan]), 99.0))


def test_apply_cap_limits_only_values_above_threshold() -> None:
    out = apply_cap(np.array([0.1, 5.0, np.nan]), 1.0)
    assert out[0] == 0.1
    assert out[1] == 1.0
    assert math.isnan(out[2])
