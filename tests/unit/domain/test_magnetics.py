"""AC43: low-latitude magnetics: forward induced TMI, analytic signal, tilt derivative."""

import numpy as np
import pytest

from porphyry_geomodel.domain.magnetics import (
    analytic_signal,
    fill_gaps,
    forward_induced_tmi,
    tilt_derivative,
)

CELL = 10.0
N = 129


def _source(width_m: float = 50.0, dx: float = 0.0, dy: float = 0.0) -> np.ndarray:
    """A compact positive-susceptibility Gaussian; rows run north to south."""
    x = (np.arange(N) - N // 2) * CELL
    xx, yy = np.meshgrid(x, -x)
    return np.exp(-(((xx - dx) ** 2 + (yy - dy) ** 2) / width_m**2))


def _argmax_xy(a: np.ndarray, sign: float = 1.0) -> tuple[float, float]:
    r, c = np.unravel_index(np.argmax(sign * a), a.shape)
    return (c - N // 2) * CELL, -(r - N // 2) * CELL


def test_at_the_pole_the_anomaly_is_a_symmetric_peak_over_the_source() -> None:
    tmi = forward_induced_tmi(
        _source(), CELL, depth_m=40.0, inclination_deg=90.0, declination_deg=0
    )
    assert _argmax_xy(tmi) == (0.0, 0.0)
    assert np.allclose(tmi, tmi[::-1, ::-1], atol=1e-9 * np.abs(tmi).max())  # point symmetry


def test_at_low_southern_latitude_the_trough_lies_south_of_the_peak() -> None:
    tmi = forward_induced_tmi(
        _source(), CELL, depth_m=40.0, inclination_deg=-26.0, declination_deg=0.3
    )
    _, y_peak = _argmax_xy(tmi)
    _, y_trough = _argmax_xy(tmi, sign=-1.0)
    assert y_trough < y_peak - 30.0
    assert abs(tmi.min()) > 0.5 * tmi.max()  # the dipolar response has a strong negative lobe


def test_low_latitude_anomaly_is_weaker_and_displaced_from_the_source() -> None:
    pole = forward_induced_tmi(_source(), CELL, 40.0, 90.0, 0.0)
    low = forward_induced_tmi(_source(), CELL, 40.0, -26.0, 0.3)
    assert np.abs(low).max() < 0.8 * np.abs(pole).max()
    assert np.hypot(*_argmax_xy(low)) > 15.0  # TMI maximum no longer sits over the source


@pytest.mark.parametrize("inclination", [90.0, -26.0, -5.0])
def test_analytic_signal_stays_closer_to_the_source_than_the_total_field(
    inclination: float,
) -> None:
    depth = 40.0
    tmi = forward_induced_tmi(_source(dx=60.0, dy=-40.0), CELL, depth, inclination, 0.3)
    xa, ya = _argmax_xy(analytic_signal(tmi, CELL))
    xt, yt = _argmax_xy(tmi)
    offset_as = np.hypot(xa - 60.0, ya + 40.0)
    offset_tmi = np.hypot(xt - 60.0, yt + 40.0)
    assert offset_as <= depth + CELL  # within one source depth of the true position
    assert offset_as <= offset_tmi
    if inclination == -5.0:
        assert offset_tmi > 60.0  # near the equator the total field is far off the source
        assert offset_as <= CELL


def test_analytic_signal_is_positive_and_has_units_of_nt_per_metre() -> None:
    tmi = forward_induced_tmi(_source(), CELL, 40.0, -26.0, 0.3) * 100.0  # nT
    amp = analytic_signal(tmi, CELL)
    assert (amp >= 0).all()
    ref = np.gradient(tmi, CELL)
    assert amp.max() >= 0.9 * np.hypot(*ref).max()  # at least the horizontal gradient


def test_analytic_signal_of_a_linear_ramp_is_its_slope() -> None:
    x = np.arange(N) * CELL
    ramp = np.tile(0.5 * x, (N, 1))  # 0.5 nT/m eastwards
    amp = analytic_signal(ramp, CELL)
    inner = amp[N // 4 : -N // 4, N // 4 : -N // 4]
    assert inner.mean() == pytest.approx(0.5, rel=0.05)


def test_tilt_is_bounded_and_is_90_over_the_centre_of_a_source_at_the_pole() -> None:
    tmi = forward_induced_tmi(_source(), CELL, 40.0, 90.0, 0.0)
    tilt = tilt_derivative(tmi, CELL)
    assert np.all(np.abs(tilt) <= 90.0 + 1e-9)
    assert tilt[N // 2, N // 2] == pytest.approx(90.0, abs=1.0)
    assert tilt.min() < -10.0  # the flanks of the thin-layer response are negative


def test_gaps_are_filled_before_the_fft_and_the_result_is_finite() -> None:
    tmi = forward_induced_tmi(_source(), CELL, 40.0, -26.0, 0.3)
    holed = tmi.copy()
    holed[:8, :] = np.nan
    holed[:, -6:] = np.nan
    filled = fill_gaps(holed)
    assert np.isfinite(filled).all()
    assert np.allclose(filled[20:-20, 20:-20], tmi[20:-20, 20:-20])
    amp = analytic_signal(holed, CELL)
    assert np.isfinite(amp[np.isfinite(holed)]).all()
    assert np.isnan(amp[~np.isfinite(holed)]).all()  # gaps stay gaps


def test_all_nan_grid_is_rejected() -> None:
    with pytest.raises(ValueError, match="no finite"):
        fill_gaps(np.full((4, 4), np.nan))
