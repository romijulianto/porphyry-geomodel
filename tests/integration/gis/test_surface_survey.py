"""The synthetic surface surveys are seeded and consistent with the deposit geometry."""

import numpy as np
import pandas as pd

from porphyry_geomodel.infrastructure.synthetic.surface import SurfaceSurveyGenerator
from porphyry_geomodel.infrastructure.synthetic.surface_config import SurfaceSurveyConfig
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


def test_magnetics_high_over_core_and_low_over_phyllic_halo() -> None:
    gen = _generator()
    mag = gen.magnetics()
    r = gen._radius(mag["x_mine"].to_numpy(), mag["y_mine"].to_numpy())
    far = mag["tmi_nt"][r > 3.0].median()
    assert mag["tmi_nt"][r < 0.4].median() > far + 200.0
    halo = mag["tmi_nt"][(r > 1.15) & (r < 1.35)].median()
    assert halo < far - 40.0


def test_rockchip_codes_come_from_the_code_lists() -> None:
    from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository

    std = CodeListRepository().load()
    rock = _generator().rockchip()
    assert set(rock["lith_code"]) <= std.codes("lithology")
    assert set(rock["alteration"]) <= std.codes("alteration")
    assert set(rock["weathering"]) <= std.codes("weathering")
    assert set(rock["sample_type"]) <= std.codes("sample_type")
