"""The synthetic surface surveys are seeded and consistent with the deposit geometry."""

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.infrastructure.synthetic.surface import SurfaceSurveyGenerator
from porphyry_geomodel.infrastructure.synthetic.surface_config import (
    MagneticSurveyConfig,
    SurfaceSurveyConfig,
)
from tests.conftest import small_config


def _generator(seed: int | None = None) -> SurfaceSurveyGenerator:
    return SurfaceSurveyGenerator(small_config(seed), SurfaceSurveyConfig())


def test_same_seed_gives_identical_surveys_and_other_seed_differs() -> None:
    a, b, c = _generator().generate(), _generator().generate(), _generator(7).generate()
    pd.testing.assert_frame_equal(a.soil, b.soil)
    pd.testing.assert_frame_equal(a.mag, b.mag)
    assert not np.allclose(a.soil["cu_ppm"], c.soil["cu_ppm"])


def test_soil_anomalies_sit_over_the_stock() -> None:
    gen = _generator()
    soil = gen.soil()
    r = gen._radius(soil["x_mine"].to_numpy(), soil["y_mine"].to_numpy())
    core, ring, far = r < 0.5, (r > 0.8) & (r < 1.3), r > 3.0
    for element in ("au_ppb", "mo_ppm"):
        assert soil[element][core].median() > 8 * soil[element][far].median(), element
    # arsenic is a distal halo: highest in the ring, not in the core
    assert soil["as_ppm"][ring].median() > soil["as_ppm"][core].median()
    assert soil["as_ppm"][ring].median() > 2 * soil["as_ppm"][far].median()


def test_copper_is_depleted_over_the_leached_cap() -> None:
    gen = _generator()
    soil = gen.soil()
    r = gen._radius(soil["x_mine"].to_numpy(), soil["y_mine"].to_numpy())
    core, ring = r < 0.35, (r > 0.8) & (r < 1.2)
    assert soil["cu_ppm"][core].median() < soil["cu_ppm"][ring].median()


def _mag_generator(inclination: float) -> SurfaceSurveyGenerator:
    mag = MagneticSurveyConfig(inclination_deg=inclination, noise_sd_nt=0.0, line_level_sd_nt=0.0)
    return SurfaceSurveyGenerator(small_config(None), SurfaceSurveyConfig(mag=mag))


def test_magnetics_at_the_pole_peak_over_the_core_with_the_configured_amplitude() -> None:
    gen = _mag_generator(90.0)
    mag = gen.magnetics()
    r = gen._radius(mag["x_mine"].to_numpy(), mag["y_mine"].to_numpy())
    tmi = mag["tmi_nt"].to_numpy()
    assert tmi[r < 0.3].mean() == pytest.approx(gen.cfg.mag.core_amplitude_nt, rel=0.25)
    assert tmi[np.argmax(tmi)] > 0.0
    assert r[np.argmax(tmi)] < 0.5


def test_magnetics_at_low_latitude_are_dipolar_and_displaced_from_the_core() -> None:
    pole, low = _mag_generator(90.0).magnetics(), _mag_generator(-26.0).magnetics()
    a, b = pole["tmi_nt"].to_numpy(), low["tmi_nt"].to_numpy()
    assert b.max() < 0.8 * a.max()  # weaker positive lobe than at the pole
    assert b.min() < -0.3 * b.max()  # strong negative lobe: not the symmetric bell of a pole survey
    pole_peak = pole.iloc[int(np.argmax(a))]
    low_peak = low.iloc[int(np.argmax(b))]
    shift = np.hypot(
        pole_peak["x_mine"] - low_peak["x_mine"], pole_peak["y_mine"] - low_peak["y_mine"]
    )
    assert shift > 20.0  # the total-field maximum no longer sits over the source


def test_magnetic_readings_stay_reproducible_and_carry_the_line_structure() -> None:
    a, b = _mag_generator(-26.0).magnetics(), _mag_generator(-26.0).magnetics()
    pd.testing.assert_frame_equal(a, b)
    assert a["line_id"].nunique() > 5
