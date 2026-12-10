"""Collars and downhole readings as the surveyors deliver them (spec 004, AC64 and AC65)."""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.domain.azimuth import NorthReference
from porphyry_geomodel.domain.survey_qc import MagneticQcLimits, field_departure
from porphyry_geomodel.infrastructure.synthetic.generator import (
    SyntheticDataset,
    SyntheticPorphyryGenerator,
)
from porphyry_geomodel.infrastructure.synthetic.geology import POT, GeologyModel
from porphyry_geomodel.infrastructure.synthetic.writer import write_dataset
from porphyry_geomodel.interfaces.georeference import (
    build_delivery_frame,
    build_site_georeference,
    geomagnetic_reference,
    raw_repository,
)
from porphyry_geomodel.interfaces.settings import Settings
from tests.conftest import small_settings


@pytest.fixture(scope="module")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return small_settings(tmp_path_factory.mktemp("delivery"))


@pytest.fixture(scope="module")
def delivered(settings: Settings) -> SyntheticDataset:
    frame = build_delivery_frame(settings)
    return SyntheticPorphyryGenerator(settings.synth, frame).generate(defects=False, truth=False)


@pytest.fixture(scope="module")
def planned(settings: Settings) -> SyntheticDataset:
    """The same holes written straight in the mine grid (no delivery frame)."""
    return SyntheticPorphyryGenerator(settings.synth).generate(defects=False, truth=False)


def test_collars_are_delivered_as_srgi2013_fixes_with_method_epoch_and_accuracy(
    delivered: SyntheticDataset,
) -> None:
    c = delivered.tables["collar"]
    assert {"easting", "northing", "ellipsoidal_height_m", "survey_method", "epoch"} <= set(c)
    assert {"accuracy_m", "accuracy_v_m"} <= set(c)
    assert not {"x_mine", "y_mine", "z_rl"} & set(c)  # the mine grid is derived, not delivered
    assert set(c["survey_method"]) == {"RTK_GNSS", "DGPS"}
    acc = c.groupby("survey_method")["accuracy_m"].first().astype(float)
    assert acc["RTK_GNSS"] < 0.05 < acc["DGPS"]
    # the earliest holes were picked up by DGPS, before the RTK base was set up
    first = c.sort_values("drilled_on").iloc[0]
    assert first["survey_method"] == "DGPS"
    epoch = c["epoch"].astype(float)
    drilled = pd.to_datetime(c["drilled_on"])
    assert (epoch >= drilled.dt.year + (drilled.dt.day_of_year - 1) / 366.0).all()
    assert epoch.between(2024.0, 2027.0).all()


def test_delivered_fixes_load_back_onto_the_planned_mine_grid_collars(
    settings: Settings, delivered: SyntheticDataset, planned: SyntheticDataset, tmp_path: Path
) -> None:
    write_dataset(delivered, tmp_path, None)
    db = raw_repository(settings, tmp_path).load()
    plan = planned.tables["collar"].set_index("hole_id")
    for c in db.collars:
        p = plan.loc[c.hole_id]
        assert (c.x, c.y, c.z) == pytest.approx(
            (float(p["x_mine"]), float(p["y_mine"]), float(p["z_rl"])), abs=2e-3
        )
        assert c.geoid_undulation_m == pytest.approx(47.67, abs=0.1)


def test_a_collar_fix_reduces_by_hand_to_mine_grid_and_rl(
    settings: Settings, delivered: SyntheticDataset, tmp_path: Path
) -> None:
    # RL = h - N + 1000 with N from the geoid; plan position from the fitted similarity.
    site = build_site_georeference(settings)
    t = site.transform
    row = delivered.tables["collar"].iloc[0]
    e, n, h = (float(row[k]) for k in ("easting", "northing", "ellipsoidal_height_m"))
    (und,) = site.undulations([e], [n])
    s, r = t.scale, np.radians(t.rotation_deg)
    de, dn = (e - t.utm_e0) / s, (n - t.utm_n0) / s
    x = t.mine_e0 + de * np.cos(r) - dn * np.sin(r)
    y = t.mine_n0 + de * np.sin(r) + dn * np.cos(r)
    write_dataset(delivered, tmp_path, None)
    c = raw_repository(settings, tmp_path).load().collars[0]
    assert (c.x, c.y) == pytest.approx((x, y), abs=1e-6)
    assert c.z == pytest.approx(h - und + 1000.0, abs=1e-9)


def test_readings_come_in_each_instruments_own_north_reference(
    delivered: SyntheticDataset,
) -> None:
    s = delivered.tables["survey"]
    assert {"instrument", "north_ref", "survey_date", "declination_applied"} <= set(s)
    assert set(s["instrument"]) == {"MAG_SS", "MAG_MS", "GYRO_NS"}
    mag = s[s["instrument"].str.startswith("MAG")]
    gyro = s[s["instrument"] == "GYRO_NS"]
    assert (mag["north_ref"] == "MAG").all()
    assert (gyro["north_ref"] == "TRUE").all()
    assert (mag["declination_applied"] != "").all()
    assert (gyro["declination_applied"] == "").all()
    assert (mag["mag_field_nt"] != "").all()
    assert (gyro["mag_field_nt"] == "").all()
    # one instrument per hole
    assert (s.groupby("hole_id")["instrument"].nunique() == 1).all()
    collars = delivered.tables["collar"].set_index("hole_id")
    surveyed = pd.to_datetime(s["survey_date"])
    drilled = pd.to_datetime(s["hole_id"].map(collars["drilled_on"]))
    assert (surveyed >= drilled).all()


def test_declination_applied_is_the_wmm_value_of_the_survey_date(
    settings: Settings, delivered: SyntheticDataset
) -> None:
    ref = geomagnetic_reference(settings)
    s = delivered.tables["survey"]
    mag = s[s["north_ref"] == "MAG"]
    for _, r in mag.head(20).iterrows():
        day = date.fromisoformat(r["survey_date"])
        assert float(r["declination_applied"]) == pytest.approx(
            ref.at(day).declination_deg, abs=5e-4
        )


def test_undisturbed_readings_convert_back_to_the_planned_mine_azimuth(
    settings: Settings, delivered: SyntheticDataset, planned: SyntheticDataset, tmp_path: Path
) -> None:
    write_dataset(delivered, tmp_path, None)
    db = raw_repository(settings, tmp_path).load()
    disturbed = {(d["hole_id"], d["depth"]) for d in delivered.manifest["survey_disturbance"]}
    plan = planned.tables["survey"]
    plan_az = {(h, float(d)): float(a) for h, d, a in plan[["hole_id", "depth", "azimuth"]].values}
    for st in db.surveys:
        if (st.hole_id, st.depth) in disturbed:
            continue
        diff = (st.azimuth - plan_az[(st.hole_id, st.depth)] + 180.0) % 360.0 - 180.0
        assert abs(diff) < 0.011, (st.hole_id, st.depth)


def test_a_magnetic_reading_reduces_by_hand_to_the_mine_grid(
    settings: Settings, delivered: SyntheticDataset, tmp_path: Path
) -> None:
    # mine = magnetic + declination - convergence - mine-grid rotation
    site = build_site_georeference(settings)
    gamma, rot = site.chain.convergence_deg, site.chain.mine_rotation_deg
    s = delivered.tables["survey"]
    row = s[s["north_ref"] == "MAG"].iloc[3]
    expected = (float(row["azimuth"]) + float(row["declination_applied"]) - gamma - rot) % 360.0
    write_dataset(delivered, tmp_path, None)
    db = raw_repository(settings, tmp_path).load()
    (st,) = [x for x in db.surveys if x.hole_id == row["hole_id"] and x.depth == row["depth"]]
    assert st.azimuth == pytest.approx(expected, abs=1e-9)
    assert st.north_ref_raw == NorthReference.MAG
    assert st.instrument == row["instrument"]


def test_disturbed_stations_sit_in_the_potassic_core_and_are_recorded(
    settings: Settings, delivered: SyntheticDataset
) -> None:
    records = delivered.manifest["survey_disturbance"]
    assert records, "the small programme must cross the magnetite-bearing potassic core"
    geology = GeologyModel(settings.synth)
    for d in records:
        assert d["north_ref"] == "MAG"
        assert geology.alteration(*(np.array([v]) for v in d["xyz"]))[0] == POT
        assert d["disturbance_nt"] > 0.0
    s = delivered.tables["survey"]
    gyro_holes = set(s.loc[s["instrument"] == "GYRO_NS", "hole_id"])
    assert not gyro_holes & {d["hole_id"] for d in records}  # a gyro does not see magnetite


def test_flagged_stations_are_exactly_those_whose_field_departs(
    settings: Settings, delivered: SyntheticDataset
) -> None:
    ref, limits = geomagnetic_reference(settings), MagneticQcLimits()
    s = delivered.tables["survey"]
    mag = s[s["north_ref"] == "MAG"]
    flagged = {
        (r["hole_id"], float(r["depth"]))
        for _, r in mag.iterrows()
        if field_departure(
            float(r["mag_field_nt"]),
            float(r["mag_dip_deg"]),
            ref.at(date.fromisoformat(r["survey_date"])),
            limits,
        ).disturbed
    }
    records = delivered.manifest["survey_disturbance"]
    expected = {(d["hole_id"], d["depth"]) for d in records if d["detectable"]}
    assert flagged == expected
    assert expected  # the core gives detectable disturbance


def test_curation_queries_every_detectable_disturbed_station_and_interpolates_it(
    settings: Settings,
) -> None:
    from porphyry_geomodel.interfaces import container, geomodel_container

    dataset = container.build_generator(settings).generate(defects=True, truth=False)
    write_dataset(dataset, settings.paths.raw_dir, None)
    result = geomodel_container.build_curator(settings).execute().result
    rules = {"interpolate_disturbed_magnetic_azimuth", "planned_azimuth_disturbed_survey"}
    queried = {q.key for q in result.queries if q.rule in rules}
    excluded = {e.hole_id for e in result.excluded}
    expected = {
        f"{d['hole_id']}@{d['depth']:g}"
        for d in dataset.manifest["survey_disturbance"]
        if d["detectable"] and d["hole_id"] not in excluded
    }
    assert queried == expected
    assert expected
    curated = geomodel_container.curated_repository(settings).load()
    keyed = {f"{s.hole_id}@{s.depth:g}": s for s in curated.surveys}
    for key in expected:
        st = keyed[key]
        assert st.source in {"azimuth_interpolated", "azimuth_planned"}
        assert st.north_ref_raw == "MAG"
        assert st.azimuth_raw is not None
    # the curated extract keeps the surveyed fix next to the derived mine-grid position
    c = curated.collars[0]
    assert c.easting is not None
    assert c.ellipsoidal_height_m is not None
    assert c.z == pytest.approx(c.ellipsoidal_height_m - c.geoid_undulation_m + 1000.0, abs=0.01)
