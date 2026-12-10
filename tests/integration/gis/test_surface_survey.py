"""The synthetic surface surveys are seeded and consistent with the deposit geometry."""

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.domain.geomagnetic import FieldValue
from porphyry_geomodel.infrastructure.synthetic import surface
from porphyry_geomodel.infrastructure.synthetic.surface import SurfaceSurveyGenerator
from porphyry_geomodel.infrastructure.synthetic.surface_config import (
    MagneticSurveyConfig,
    SurfaceSurveyConfig,
)
from porphyry_geomodel.interfaces import gis_container as gc
from tests.conftest import small_config
from tests.integration.gis.conftest import GisWorkspace

#: WMM-2025 at the site (gis.azimuth), declination reduced to UTM grid north (D - gamma)
SITE_FIELD = FieldValue(0.286 - 0.0718, -18.999, 42080.0)


def _generator(seed: int | None = None) -> SurfaceSurveyGenerator:
    return SurfaceSurveyGenerator(small_config(seed), SurfaceSurveyConfig(), SITE_FIELD)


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
    mag = MagneticSurveyConfig(noise_sd_nt=0.0, line_level_sd_nt=0.0)
    field = FieldValue(SITE_FIELD.declination_deg, inclination, SITE_FIELD.total_field_nt)
    return SurfaceSurveyGenerator(small_config(None), SurfaceSurveyConfig(mag=mag), field)


def test_magnetics_at_the_pole_peak_over_the_core() -> None:
    # the susceptibilities are calibrated so that the core alone, in a vertical field of the
    # site's intensity, peaks near 420 nT, the amplitude of the earlier pole-normalised model
    gen = _mag_generator(90.0)
    mag = gen.magnetics()
    r = gen._radius(mag["x_mine"].to_numpy(), mag["y_mine"].to_numpy())
    tmi = mag["tmi_nt"].to_numpy()
    assert tmi[r < 0.3].mean() == pytest.approx(420.0, rel=0.25)
    assert tmi[np.argmax(tmi)] > 0.0
    assert r[np.argmax(tmi)] < 0.5


def test_the_anomaly_is_proportional_to_the_total_field() -> None:
    weak = FieldValue(SITE_FIELD.declination_deg, SITE_FIELD.inclination_deg, 21040.0)
    mag = MagneticSurveyConfig(noise_sd_nt=0.0, line_level_sd_nt=0.0)
    cfg = SurfaceSurveyConfig(mag=mag)
    a = SurfaceSurveyGenerator(small_config(None), cfg, SITE_FIELD).magnetics()["tmi_nt"]
    b = SurfaceSurveyGenerator(small_config(None), cfg, weak).magnetics()["tmi_nt"]
    np.testing.assert_allclose(a.to_numpy(), 2.0 * b.to_numpy(), rtol=1e-9, atol=1e-9)


def test_the_composition_root_drives_the_forward_model_with_the_wmm_field(
    gis_workspace: GisWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = gis_workspace.settings
    a = settings.gis.azimuth
    gamma = gc.build_site_georeference(settings).chain.convergence_deg
    seen: list[FieldValue] = []
    real = surface.induced_layer_tmi

    def spy(*args: object, **kwargs: object) -> np.ndarray:
        seen.append(args[4])  # type: ignore[arg-type]
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(surface, "induced_layer_tmi", spy)
    gc.build_surface_generator(settings).magnetics()
    assert seen
    field = seen[0]
    assert field.inclination_deg == a.inclination_deg == -18.999
    assert field.total_field_nt == a.total_field_nt == 42080.0
    assert field.declination_deg == pytest.approx(a.declination_deg - gamma)


def test_magnetics_at_low_latitude_are_dipolar_and_displaced_from_the_core() -> None:
    pole, low = _mag_generator(90.0).magnetics(), _mag_generator(-18.999).magnetics()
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
    a, b = _mag_generator(-18.999).magnetics(), _mag_generator(-18.999).magnetics()
    pd.testing.assert_frame_equal(a, b)
    assert a["line_id"].nunique() > 5
