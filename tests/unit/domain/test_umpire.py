"""Umpire check statistics: paired bias with its interval, RMA regression, HARD and the verdict."""

import numpy as np
import pytest

from porphyry_geomodel.domain.umpire import (
    UmpireLimits,
    rma_regression,
    t_quantile,
    umpire_statistics,
)


def _pairs(
    n: int, *, bias: float, sd_original: float, sd_umpire: float, seed: int = 7
) -> list[tuple[float, float]]:
    """Original and umpire results of one true grade: multiplicative errors, known umpire bias."""
    rng = np.random.default_rng(seed)
    truth = np.exp(rng.normal(np.log(0.4), 0.9, n))
    original = truth * np.exp(rng.normal(0.0, sd_original, n))
    umpire = truth * (1.0 + bias) * np.exp(rng.normal(0.0, sd_umpire, n))
    return list(zip(original.tolist(), umpire.tolist(), strict=True))


@pytest.mark.parametrize(
    ("p", "df", "expected"),
    [(0.975, 10, 2.2281), (0.975, 30, 2.0423), (0.975, 100, 1.9840), (0.995, 5, 4.0321)],
)
def test_the_student_t_quantile_matches_published_tables(p: float, df: int, expected: float) -> None:
    assert t_quantile(p, df) == pytest.approx(expected, abs=1e-3)


def test_the_t_quantile_approaches_the_normal_one_for_large_samples() -> None:
    assert t_quantile(0.975, 1_000_000) == pytest.approx(1.95996, abs=1e-3)
    assert t_quantile(0.5, 12) == pytest.approx(0.0, abs=1e-9)
    assert t_quantile(0.025, 12) == pytest.approx(-t_quantile(0.975, 12), abs=1e-9)


def test_the_rma_line_recovers_a_known_slope_and_intercept() -> None:
    rng = np.random.default_rng(3)
    x = rng.uniform(0.1, 2.0, 500)
    y = 0.05 + 1.04 * x + rng.normal(0.0, 0.03, 500)
    fit = rma_regression(x.tolist(), y.tolist())
    assert fit.slope == pytest.approx(1.04, abs=0.03)
    assert fit.intercept == pytest.approx(0.05, abs=0.03)
    assert fit.slope_ci[0] < 1.04 < fit.slope_ci[1]


def test_the_rma_slope_does_not_depend_on_which_variable_is_on_the_x_axis() -> None:
    rng = np.random.default_rng(5)
    x = rng.uniform(0.1, 2.0, 300)
    y = 1.1 * x + rng.normal(0.0, 0.1, 300)
    forward = rma_regression(x.tolist(), y.tolist()).slope
    backward = rma_regression(y.tolist(), x.tolist()).slope
    assert forward * backward == pytest.approx(1.0, rel=1e-9)


def test_the_bias_interval_contains_the_true_bias_and_the_regression_matches_it() -> None:
    s = umpire_statistics(
        _pairs(400, bias=0.04, sd_original=0.02, sd_umpire=0.03), "cu", UmpireLimits(), 0.001
    )
    assert s.n_pairs == 400
    low, high = s.bias_ci_pct
    assert low - 0.3 <= 4.0 <= high + 0.3
    assert s.bias_pct == pytest.approx(4.0, abs=0.5)
    assert s.bias_significant
    assert s.rma.slope == pytest.approx(1.04, abs=0.02)
    assert s.rma.slope_ci[0] <= 1.04 + 0.01 and s.rma.slope_ci[1] >= 1.04 - 0.01


def test_hard_percentiles_follow_the_known_precision() -> None:
    # ln-ratio sd of the pairs is sqrt(0.02^2 + 0.03^2) = 0.036; HARD is half the relative
    # difference, so about 0.5 * 1.645 * 0.036 = 0.030 at the 90th percentile.
    s = umpire_statistics(
        _pairs(2000, bias=0.0, sd_original=0.02, sd_umpire=0.03), "cu", UmpireLimits(), 0.001
    )
    assert s.hard_p50 < s.hard_p90 < s.hard_p95
    assert s.hard_p90 == pytest.approx(0.030, abs=0.004)


def test_an_unbiased_precise_umpire_passes() -> None:
    s = umpire_statistics(
        _pairs(300, bias=0.0, sd_original=0.02, sd_umpire=0.03), "cu", UmpireLimits(), 0.001
    )
    assert s.passed
    assert s.failures == ()
    assert not s.bias_significant or abs(s.bias_pct) < 1.0


def test_a_biased_umpire_fails_on_bias_and_slope() -> None:
    s = umpire_statistics(
        _pairs(300, bias=0.10, sd_original=0.02, sd_umpire=0.03), "cu", UmpireLimits(), 0.001
    )
    assert not s.passed
    assert "bias" in s.failures
    assert "slope" in s.failures


def test_an_imprecise_umpire_fails_on_hard() -> None:
    s = umpire_statistics(
        _pairs(300, bias=0.0, sd_original=0.08, sd_umpire=0.12), "cu", UmpireLimits(), 0.001
    )
    assert not s.passed
    assert "hard" in s.failures


def test_pairs_near_the_detection_limit_are_excluded_and_counted() -> None:
    pairs = [(0.002, 0.003)] * 5 + _pairs(100, bias=0.0, sd_original=0.02, sd_umpire=0.03)
    s = umpire_statistics(pairs, "cu", UmpireLimits(min_dl_multiplier=5.0), 0.001)
    assert s.n_excluded == 5
    assert s.n_pairs == 100


def test_too_few_pairs_give_no_verdict() -> None:
    s = umpire_statistics(
        _pairs(10, bias=0.0, sd_original=0.02, sd_umpire=0.03), "cu", UmpireLimits(), 0.001
    )
    assert not s.passed
    assert s.failures == ("pairs",)


def test_limits_come_from_the_arguments() -> None:
    pairs = _pairs(300, bias=0.04, sd_original=0.02, sd_umpire=0.03)
    strict = umpire_statistics(pairs, "cu", UmpireLimits(bias_pct_max=2.0), 0.001)
    loose = umpire_statistics(pairs, "cu", UmpireLimits(bias_pct_max=6.0), 0.001)
    assert "bias" in strict.failures
    assert "bias" not in loose.failures
