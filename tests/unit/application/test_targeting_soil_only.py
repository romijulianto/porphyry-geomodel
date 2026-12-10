"""AC81: the geochemical layer grids soil alone; rock chips are posted, not pooled."""

import numpy as np
import pytest

from porphyry_geomodel.application.gis_ports import EvidenceInputs, GeochemPoints, GridSpec
from porphyry_geomodel.application.run_targeting import RunTargeting, TargetingParams

GRID = GridSpec(west=0.0, north=1000.0, cell=25.0, nx=40, ny=40, epsg=9490)


def _points(medium: str, n: int, seed: int, shift: float = 0.0) -> GeochemPoints:
    rng = np.random.default_rng(seed)
    return GeochemPoints(
        medium,
        rng.uniform(0, 1000, n),
        rng.uniform(0, 1000, n),
        {k: rng.lognormal(shift, 0.5, n) for k in ("au_ppb", "mo_ppm", "cu_ppm")},
    )


class _Source:
    def __init__(self, rock_shift: float) -> None:
        gx, gy = GRID.centres()
        d = np.hypot(gx - 500, gy - 500)
        self._data = EvidenceInputs(
            grid=GRID,
            tmi_nt=100.0 * np.exp(-d / 200),
            analytic_signal_nt_m=1.5 * np.exp(-d / 200),
            geochem=(_points("soil", 150, 1), _points("rockchip", 30, 2, rock_shift)),
            intrusive_easting=np.array([450.0, 550.0, 500.0, 480.0]),
            intrusive_northing=np.array([450.0, 550.0, 520.0, 470.0]),
            structure=(500.0, 500.0, 45.0),
        )

    def load(self) -> EvidenceInputs:
        return self._data


class _Gridder:
    def __init__(self) -> None:
        self.n_points: list[int] = []

    def grid(self, spec, easting, northing, values):  # type: ignore[no-untyped-def]
        self.n_points.append(len(easting))
        gx, gy = spec.centres()
        return np.interp(np.hypot(gx - 500, gy - 500), [0, 400], [4.0, 0.0]) + 0 * values.mean()


class _Truth:
    def footprint(self, spec):  # type: ignore[no-untyped-def]
        gx, gy = spec.centres()
        return np.hypot(gx - 500, gy - 500) < 100, np.ones((spec.ny, spec.nx), bool)


class _Writer:
    def write(self, result) -> None:  # type: ignore[no-untyped-def]
        self.result = result


def _run(rock_shift: float = 0.0):  # type: ignore[no-untyped-def]
    gridder, writer = _Gridder(), _Writer()
    result = RunTargeting(
        _Source(rock_shift), gridder, _Truth(), writer, TargetingParams(cv_block_m=200.0)
    ).execute()
    return result, gridder


def test_only_the_soil_samples_reach_the_gridder() -> None:
    _, gridder = _run()
    assert gridder.n_points == [150]  # 30 rock chips are not part of the grid


def test_rock_chips_change_nothing_in_the_prospectivity_and_are_posted_with_the_result() -> None:
    a, _ = _run(0.0)
    b, _ = _run(3.0)
    assert np.array_equal(a.prospectivity, b.prospectivity, equal_nan=True)
    assert [m.medium for m in a.posted_geochem] == ["rockchip"]
    assert len(a.posted_geochem[0].easting) == 30


def test_a_missing_soil_survey_is_an_error_not_a_silent_fallback() -> None:
    src = _Source(0.0)
    src._data = EvidenceInputs(**{**src._data.__dict__, "geochem": (_points("rockchip", 30, 2),)})
    with pytest.raises(ValueError, match="soil"):
        RunTargeting(src, _Gridder(), _Truth(), _Writer(), TargetingParams()).execute()
