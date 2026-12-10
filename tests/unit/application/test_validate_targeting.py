"""AC44: layer ablation, success-rate curve and blocked spatial cross-validation of the targets."""

import numpy as np
import pytest

from porphyry_geomodel.application.validate_targeting import (
    ValidateTargeting,
    ValidationParams,
)

WEIGHTS = {"geochem": 0.4, "magnetic": 0.2, "contact": 0.3, "structure": 0.1}


def _world(kind: str, seed: int = 0):
    """A 40 x 40 cell map with a circular footprint; layers are noisy views of the truth.

    ``kind`` sets the contact layer: ``informative`` (a sharp view of the truth), ``noise``
    (unrelated) or ``redundant`` (a near copy of the geochemical layer).
    """
    rng = np.random.default_rng(seed)
    n = 40
    gx, gy = np.meshgrid(np.arange(n) * 25.0 + 12.5, np.arange(n) * 25.0 + 12.5)
    d = np.hypot(gx - 500.0, gy - 500.0)
    footprint = d < 150.0
    truth_signal = np.clip(1.0 - d / 400.0, 0, 1)

    def noisy(sd: float) -> np.ndarray:
        return np.clip(truth_signal + rng.normal(0, sd, gx.shape), 0.0, 1.0)

    geochem = noisy(0.08)
    contact = {
        "informative": noisy(0.05),
        "noise": rng.random(gx.shape),
        "redundant": np.clip(geochem + rng.normal(0, 0.01, gx.shape), 0.0, 1.0),
    }[kind]
    memberships = {
        "geochem": geochem,
        "magnetic": noisy(0.25),
        "contact": contact,
        "structure": rng.random(gx.shape),
    }
    usable = np.ones(gx.shape, dtype=bool)
    return memberships, usable, gx, gy, footprint, usable.copy()


def _run(kind: str, **kw: object):
    memberships, usable, gx, gy, footprint, covered = _world(kind)
    params = ValidationParams(WEIGHTS, 0.8, block_m=200.0, n_folds=4, buffer_blocks=0, seed=7, **kw)
    return ValidateTargeting(params).execute(memberships, usable, gx, gy, footprint, covered)


def test_headline_aucs_match_a_direct_computation() -> None:
    from porphyry_geomodel.domain.fuzzy import fuzzy_gamma
    from porphyry_geomodel.domain.roc import roc_auc

    memberships, _, _, _, footprint, _ = _world("informative")
    report = _run("informative")
    direct = roc_auc(fuzzy_gamma(memberships, WEIGHTS, 0.8).ravel(), footprint.ravel())
    assert report.auc == pytest.approx(direct)


def test_an_informative_contact_layer_shows_up_in_the_ablation() -> None:
    report = _run("informative")
    assert report.layer_auc["contact"] > 0.95
    assert report.auc_without_contact <= report.auc + 1e-9
    assert set(report.drop_one_auc) == set(WEIGHTS)


def test_a_redundant_contact_layer_adds_nothing_and_the_report_says_so() -> None:
    report = _run("redundant")
    assert report.contact_geochem_correlation > 0.95
    assert report.contact_adds_auc == pytest.approx(0.0, abs=0.01)
    assert "does not contribute" in report.contact_verdict


def test_an_unrelated_contact_layer_lowers_the_auc_and_the_report_says_so() -> None:
    report = _run("noise")
    assert report.layer_auc["contact"] == pytest.approx(0.5, abs=0.1)
    assert report.contact_adds_auc < -0.01
    assert "lowers the AUC" in report.contact_verdict


def test_success_rate_curve_is_monotone_and_ends_at_one() -> None:
    report = _run("informative")
    assert report.success_area[0] == 0.0
    assert report.success_full[-1] == pytest.approx(1.0)
    assert np.all(np.diff(report.success_full) >= -1e-12)
    assert report.capture_at(0.10) > 0.6  # the top tenth of the area holds most of the footprint


def test_spatial_cv_reports_every_usable_fold_with_four_methods() -> None:
    report = _run("informative")
    cv = report.spatial_cv
    assert cv.n_folds == 4
    assert len(cv.folds) + cv.n_skipped == 4
    assert len(cv.folds) >= 2
    for f in cv.folds:
        assert f.n_positive > 0
        assert 0.0 <= f.auc_expert <= 1.0
        assert 0.0 <= f.auc_logistic <= 1.0
    assert cv.mean("auc_expert") > 0.8


def test_logistic_weights_follow_the_informative_layers() -> None:
    report = _run("informative")
    w = report.logistic_weights
    assert w["contact"] > w["structure"]
    assert w["geochem"] > w["structure"]


def test_folds_without_positives_in_test_or_training_are_skipped_not_scored() -> None:
    memberships, usable, gx, gy, footprint, covered = _world("informative")
    tiny = np.zeros_like(footprint)
    tiny[5, 5] = tiny[32, 32] = True  # two positive cells in distant blocks
    params = ValidationParams(WEIGHTS, 0.8, block_m=100.0, n_folds=4, buffer_blocks=0, seed=3)
    report = ValidateTargeting(params).execute(memberships, usable, gx, gy, tiny, covered)
    cv = report.spatial_cv
    assert len(cv.folds) <= 2  # at most the two folds that hold a positive cell
    assert cv.n_skipped == 4 - len(cv.folds)
    assert all(f.n_positive >= 1 for f in cv.folds)


def test_validation_is_reproducible_for_a_seed() -> None:
    a, b = _run("informative"), _run("informative")
    assert a.spatial_cv.folds == b.spatial_cv.folds


def test_the_report_carries_seeded_bootstrap_intervals_and_the_positive_count() -> None:
    """AC81: the AUC comes with a cell and a block bootstrap interval, reproducible by seed."""
    a, b = _run("informative"), _run("informative")
    assert a.auc_ci.method == "cell"
    assert a.auc_ci_block.method == "block"
    for ci in (a.auc_ci, a.auc_ci_block):
        assert ci.lower <= a.auc <= ci.upper
        assert ci.n_positive == a.n_positive > 0
    assert (a.auc_ci.lower, a.auc_ci.upper) == (b.auc_ci.lower, b.auc_ci.upper)
    assert (a.auc_ci_block.lower, a.auc_ci_block.upper) == (
        b.auc_ci_block.lower,
        b.auc_ci_block.upper,
    )
    assert a.auc_ci_block.upper - a.auc_ci_block.lower >= a.auc_ci.upper - a.auc_ci.lower - 1e-9
