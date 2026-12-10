"""QA/QC statistics: CRM z-scores, consecutive-warning rule, blanks, duplicates (AC4)."""

import math

import pytest

from porphyry_geomodel.domain.qaqc import (
    QcStatus,
    blank_exceeds,
    blank_threshold,
    classify_z,
    flag_series,
    hard,
    hard_percentile,
    relative_difference,
    z_score,
)


def test_z_score() -> None:
    assert z_score(1.06, 1.00, 0.02) == pytest.approx(3.0)
    assert z_score(0.98, 1.00, 0.02) == pytest.approx(-1.0)


@pytest.mark.parametrize(
    ("z", "status"),
    [
        (0.0, QcStatus.OK),
        (2.0, QcStatus.OK),
        (2.01, QcStatus.WARNING),
        (-2.5, QcStatus.WARNING),
        (3.0, QcStatus.WARNING),
        (3.01, QcStatus.FAILURE),
        (-4.0, QcStatus.FAILURE),
    ],
)
def test_classify_z_limits(z: float, status: QcStatus) -> None:
    assert classify_z(z) is status


def test_two_consecutive_warnings_on_the_same_side_are_flagged() -> None:
    flags = flag_series([0.1, 2.3, 2.6, -0.2])
    assert flags == [QcStatus.OK, QcStatus.WARNING, QcStatus.CONSECUTIVE_WARNING, QcStatus.OK]


def test_warnings_on_opposite_sides_are_not_consecutive_warnings() -> None:
    assert flag_series([2.3, -2.4]) == [QcStatus.WARNING, QcStatus.WARNING]


def test_failure_is_kept_in_series() -> None:
    assert flag_series([3.5, 0.0]) == [QcStatus.FAILURE, QcStatus.OK]


def test_blank_threshold_is_n_times_detection_limit() -> None:
    assert blank_threshold(0.001, 5.0) == pytest.approx(0.005)
    assert blank_exceeds(0.0051, 0.001, 5.0)
    assert not blank_exceeds(0.005, 0.001, 5.0)


def test_relative_difference_and_hard() -> None:
    assert relative_difference(1.0, 1.2) == pytest.approx(0.2 / 1.1)
    assert hard(1.0, 1.2) == pytest.approx(0.2 / 2.2)
    assert hard(0.0, 0.0) == 0.0
    assert math.isclose(hard(2.0, 2.0), 0.0)


def test_hard_percentile() -> None:
    pairs = [(1.0, 1.0)] * 9 + [(1.0, 3.0)]
    assert hard_percentile(pairs, 50.0) == 0.0
    assert hard_percentile(pairs, 100.0) == pytest.approx(0.5)
    assert math.isnan(hard_percentile([], 90.0))
