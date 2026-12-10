"""The raw tables as the surveyor and the survey contractor deliver them are converted on load.

Spec 004, AC64 and AC65: collars arrive on SRGI2013 / UTM 50S with ellipsoidal heights, survey
readings in the instrument's own north reference. The repository hands the domain mine-grid
positions, reduced levels and mine-grid azimuths, so desurvey and compositing do not change.
"""

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from porphyry_geomodel.domain.azimuth import AzimuthChain, NorthReference
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.georeference import CollarPosition, collar_fix_to_mine
from porphyry_geomodel.infrastructure.csv_repository import (
    CsvDrillholeRepository,
    GeoreferenceMissingError,
)

T = MineGridTransform(10000.0, 20000.0, 270000.0, 9780000.0, 27.0, rl_offset=1000.0, scale=1.0)
N_SITE = 47.667


class FakeGeoreference:
    """Constant geoid, the chain of the test module, the transform above."""

    chain = AzimuthChain(declination_deg=0.0, convergence_deg=0.0718, mine_rotation_deg=27.0)

    def collars_to_mine(
        self,
        easting: Sequence[float],
        northing: Sequence[float],
        ellipsoidal_height_m: Sequence[float],
    ) -> list[CollarPosition]:
        return [
            CollarPosition(*collar_fix_to_mine(e, n, h, N_SITE, T), N_SITE)
            for e, n, h in zip(easting, northing, ellipsoidal_height_m, strict=True)
        ]

    def azimuth_to_mine(
        self, reading_deg: float, north_ref: NorthReference, declination_deg: float | None
    ) -> float:
        return self.chain.reference_to_mine(reading_deg, north_ref, declination_deg)


COLLAR = (
    "hole_id,easting,northing,ellipsoidal_height_m,epoch,survey_method,accuracy_m,accuracy_v_m,"
    "max_depth,hole_type,drilled_on,precollar_m,plan_azimuth,plan_dip\n"
    "BH001,270000.000,9780000.000,497.717,2024.105,RTK_GNSS,0.02,0.03,60.0,DD,2024-02-01,0.0,"
    "315.0,-60.0\n"
)
SURVEY = (
    "hole_id,depth,azimuth,dip,instrument,north_ref,survey_date,declination_applied,"
    "mag_field_nt,mag_dip_deg\n"
    "BH001,0.0,315.00,-60.00,MAG_SS,MAG,2024-02-02,0.342,42114,-19.32\n"
    "BH001,30.0,315.00,-60.00,GYRO_NS,TRUE,2024-02-05,,,\n"
)


def _write(directory: Path, collar: str = COLLAR, survey: str = SURVEY) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "collar.csv").write_text(collar, encoding="utf-8")
    (directory / "survey.csv").write_text(survey, encoding="utf-8")
    (directory / "assay.csv").write_text(
        "sample_id,hole_id,from_m,to_m,cu_pct,au_ppm,batch_id\n", encoding="utf-8"
    )
    (directory / "lithology.csv").write_text(
        "hole_id,from_m,to_m,lith_code,weathering\n", encoding="utf-8"
    )
    (directory / "qc.csv").write_text(
        "sample_id,batch_id,qc_type,cu_pct,au_ppm,crm_id,parent_sample_id,preceding_sample_id\n",
        encoding="utf-8",
    )
    (directory / "crm.csv").write_text("crm_id,cu_cert,cu_sd,au_cert,au_sd\n", encoding="utf-8")
    return directory


def test_delivered_collar_is_converted_to_mine_grid_and_rl(tmp_path: Path) -> None:
    db = CsvDrillholeRepository(_write(tmp_path), FakeGeoreference()).load()
    (c,) = db.collars
    assert (c.x, c.y) == pytest.approx((10000.0, 20000.0), abs=1e-9)
    assert c.z == pytest.approx(1450.050, abs=1e-9)  # 497.717 - 47.667 + 1000
    assert (c.easting, c.northing, c.ellipsoidal_height_m) == (270000.0, 9780000.0, 497.717)
    assert c.geoid_undulation_m == N_SITE
    assert (c.survey_method, c.survey_epoch, c.accuracy_m, c.accuracy_v_m) == (
        "RTK_GNSS",
        2024.105,
        0.02,
        0.03,
    )


def test_delivered_readings_are_converted_to_mine_grid_azimuths(tmp_path: Path) -> None:
    db = CsvDrillholeRepository(_write(tmp_path), FakeGeoreference()).load()
    mag, gyro = db.surveys
    # MAG 315 + 0.342 - 0.0718 - 27 ; TRUE 315 - 0.0718 - 27
    assert mag.azimuth == pytest.approx(288.2702, abs=1e-9)
    assert gyro.azimuth == pytest.approx(287.9282, abs=1e-9)
    assert (mag.azimuth_raw, mag.north_ref_raw, mag.instrument) == (315.0, "MAG", "MAG_SS")
    assert mag.survey_date == date(2024, 2, 2)
    assert (mag.declination_applied, mag.mag_field_nt, mag.mag_dip_deg) == (0.342, 42114.0, -19.32)
    assert gyro.declination_applied is None
    assert gyro.mag_field_nt is None


def test_delivered_tables_without_a_georeference_are_refused(tmp_path: Path) -> None:
    with pytest.raises(GeoreferenceMissingError, match="collar"):
        CsvDrillholeRepository(_write(tmp_path)).load()
    mine_collar = (
        "hole_id,x_mine,y_mine,z_rl,max_depth,hole_type,drilled_on\n"
        "BH001,10000,20000,1450,60,DD,2024-02-01\n"
    )
    with pytest.raises(GeoreferenceMissingError, match="survey"):
        CsvDrillholeRepository(_write(tmp_path / "b", collar=mine_collar)).load()


def test_mine_grid_tables_need_no_georeference(tmp_path: Path) -> None:
    collar = (
        "hole_id,x_mine,y_mine,z_rl,max_depth,hole_type,drilled_on\n"
        "BH001,10000,20000,1450,60,DD,2024-02-01\n"
    )
    survey = (
        "hole_id,depth,azimuth,dip,source,north_ref,azimuth_raw,north_ref_raw,instrument\n"
        "BH001,0.0,288.27,-60.00,measured,MINE,315.00,MAG,MAG_SS\n"
    )
    db = CsvDrillholeRepository(_write(tmp_path, collar=collar, survey=survey)).load()
    (s,) = db.surveys
    assert s.azimuth == 288.27  # curated tables are already on the mine grid
    assert (s.azimuth_raw, s.north_ref_raw, s.instrument) == (315.0, "MAG", "MAG_SS")
