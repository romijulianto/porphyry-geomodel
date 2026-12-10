"""Top-cut selection from the log-probability plot, the decile analysis and the cutting curve."""

import numpy as np
import pytest

from porphyry_geomodel.domain.top_cut import (
    TopCutRules,
    cutting_curve,
    decile_analysis,
    log_probability,
    select_top_cut,
)


def lognormal(n: int, sigma: float, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.exp(rng.normal(-1.0, sigma, n))


def test_decile_analysis_shares_of_metal_by_length() -> None:
    values = np.arange(1.0, 101.0)  # 1..100, equal lengths
    d = decile_analysis(values, np.ones(100))
    total = values.sum()
    assert d.top_decile_share == pytest.approx(values[90:].sum() / total)
    assert d.top_percentile_share == pytest.approx(100.0 / total)
    assert d.percentile_shares[-1] == pytest.approx(100.0 / total)
    assert d.percentile_shares[-2] == pytest.approx(99.0 / total)
    # shares are by length: a 3 m top sample fills the whole top percentile (1.02 m of 102 m)
    lengths = np.ones(100)
    lengths[-1] = 3.0
    heavy = decile_analysis(values, lengths)
    metal = total + 2 * 100.0
    assert heavy.top_percentile_share == pytest.approx(1.02 * 100.0 / metal)
    assert heavy.top_decile_share == pytest.approx((300 + sum(range(93, 100)) + 0.2 * 92) / metal)


def test_log_probability_points_are_sorted_with_normal_scores() -> None:
    lp = log_probability(np.array([3.0, 1.0, 2.0, 4.0]), np.ones(4))
    assert list(lp.values) == [1.0, 2.0, 3.0, 4.0]
    assert lp.normal_scores[0] < 0 < lp.normal_scores[-1]
    assert lp.normal_scores[0] == pytest.approx(-lp.normal_scores[-1])


def test_cutting_curve_reports_metal_removed_and_samples_cut() -> None:
    values = np.array([1.0, 1.0, 2.0, 10.0])
    lengths = np.array([2.0, 2.0, 2.0, 1.0])
    curve = cutting_curve(values, lengths, np.array([2.0, 5.0, 20.0]))
    metal = (values * lengths).sum()
    assert curve.metal_removed[0] == pytest.approx((10.0 - 2.0) * 1.0 / metal)
    assert curve.metal_removed[1] == pytest.approx((10.0 - 5.0) * 1.0 / metal)
    assert curve.metal_removed[2] == 0.0
    assert list(curve.samples_cut) == [1, 1, 0]
    assert curve.cv[2] > curve.cv[0]


def test_a_well_behaved_lognormal_domain_needs_no_cap() -> None:
    values = lognormal(2000, 0.45)
    choice = select_top_cut(values, np.full(values.size, 4.0), TopCutRules())
    assert choice.cap is None
    assert choice.samples_cut == 0
    assert choice.metal_removed == 0.0
    assert not choice.departure
    assert "no outlier population" in choice.reason


def test_an_outlier_population_is_cut_where_it_leaves_the_main_line() -> None:
    values = lognormal(2000, 0.45)
    outliers = np.array([8.0, 9.5, 11.0, 14.0, 20.0, 30.0])  # far above the lognormal tail
    data = np.concatenate([values, outliers])
    choice = select_top_cut(data, np.full(data.size, 4.0), TopCutRules())
    assert choice.departure
    assert choice.cap is not None
    assert values.max() <= choice.cap < outliers.min()
    assert choice.samples_cut == outliers.size
    capped = np.minimum(data, choice.cap)
    expected = 1.0 - capped.sum() / data.sum()
    assert choice.metal_removed == pytest.approx(expected)
    assert choice.cv_capped < choice.cv_raw


def test_a_concentrated_top_percentile_triggers_a_cap_even_without_a_clear_break() -> None:
    rng = np.random.default_rng(3)
    base = np.full(990, 0.1) * np.exp(rng.normal(0, 0.05, 990))
    top = np.linspace(2.0, 6.0, 10)  # top 1 % holds about 30 % of the metal
    data = np.concatenate([base, top])
    rules = TopCutRules(departure_log=10.0)  # switch off the log-probability test
    choice = select_top_cut(data, np.ones(data.size), rules)
    assert choice.deciles.top_percentile_share > 0.10
    assert choice.cap is not None
    assert choice.samples_cut >= 1
    assert "decile" in choice.reason


def test_missing_values_are_ignored_and_too_few_values_are_not_capped() -> None:
    choice = select_top_cut(np.array([np.nan, 1.0, 2.0]), np.ones(3), TopCutRules())
    assert choice.cap is None
    assert choice.n == 2
    with pytest.raises(ValueError, match="lengths"):
        select_top_cut(np.ones(3), np.ones(2), TopCutRules())
