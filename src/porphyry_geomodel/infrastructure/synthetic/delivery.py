"""The surveyors' delivery of the synthetic drilling programme (spec 004, AC64 and AC65).

The holes are planned and sampled in the mine grid. What a mine surveyor and a downhole survey
contractor hand over is different, and this module writes that:

* **Collars**: a GNSS fix on SRGI2013 / UTM zone 50S (EPSG:9490), easting, northing and the
  *ellipsoidal* height ``h`` (GNSS measures heights above the ellipsoid, not above the geoid),
  with the method, the observation epoch and the stated accuracy. The fix is the exact image of
  the planned collar through the fitted mine-grid transformation and the geoid, rounded to the
  millimetre: the samples are taken along that collar, so no separate position error is added
  (TD-020).
* **Downhole readings**: in the north reference of the instrument. A magnetic single-shot reads
  during drilling, a magnetic multishot and a north-seeking gyro at the end of the hole. A
  magnetic reading is a magnetic azimuth (``north_ref = MAG``) with the WMM declination of its
  survey date in ``declination_applied``; a gyro reading is a true azimuth (``TRUE``).
* **Magnetite disturbance**: a magnetic station inside the potassic core (magnetite-bearing in
  this deposit model) may see a local field, a vector of random direction added to the reference
  field. The tool then reads from the apparent north and reports the total field and dip it saw.
  Each disturbed station is recorded in the manifest, with whether the field departure exceeds
  the survey QC limits (``detectable``): a disturbance at right angles to the field changes the
  azimuth but hardly the total field or the dip, so the QC cannot catch every disturbed station.
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from porphyry_geomodel.domain.azimuth import NorthReference
from porphyry_geomodel.domain.geomagnetic import (
    GeomagneticReference,
    apparent_field,
    magnetic_reading,
)
from porphyry_geomodel.domain.survey_qc import MagneticQcLimits, field_departure
from porphyry_geomodel.infrastructure.georeference import SiteGeoreference
from porphyry_geomodel.infrastructure.synthetic.config import SurveyDeliveryConfig
from porphyry_geomodel.infrastructure.synthetic.drilling import PlannedHole
from porphyry_geomodel.infrastructure.synthetic.geology import POT, GeologyModel

MAG_SINGLE_SHOT, MAG_MULTISHOT, GYRO = "MAG_SS", "MAG_MS", "GYRO_NS"
INSTRUMENT_NORTH = {
    MAG_SINGLE_SHOT: NorthReference.MAG,
    MAG_MULTISHOT: NorthReference.MAG,
    GYRO: NorthReference.TRUE,
}
RTK, DGPS = "RTK_GNSS", "DGPS"


@dataclass(frozen=True)
class DeliveryFrame:
    """What the surveyors work in: the site georeference and the reference geomagnetic field."""

    georeference: SiteGeoreference
    geomagnetic: GeomagneticReference
    qc_limits: MagneticQcLimits = field(default_factory=MagneticQcLimits)


@dataclass(frozen=True)
class SurveyDelivery:
    """Delivered survey table, the record of the disturbed stations and the instrument per hole."""

    table: pd.DataFrame
    disturbance: list[dict[str, Any]]
    instruments: dict[str, str]


def decimal_year(day: date) -> float:
    """Calendar date as a decimal year (the GNSS observation epoch)."""
    start = date(day.year, 1, 1)
    length = (date(day.year + 1, 1, 1) - start).days
    return day.year + (day - start).days / length


def end_of_hole(hole: PlannedHole, cfg: SurveyDeliveryConfig) -> date:
    """Date the hole reaches its final depth."""
    return hole.drilled_on + timedelta(days=math.ceil(hole.max_depth / cfg.drill_rate_m_per_day))


def _f(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}"


def assign_instruments(
    holes: list[PlannedHole], cfg: SurveyDeliveryConfig, rng: np.random.Generator
) -> dict[str, str]:
    """One survey instrument per hole, in the configured proportions."""
    n = len(holes)
    n_gyro = round(cfg.gyro_fraction * n)
    n_multishot = round(cfg.multishot_fraction * (n - n_gyro))
    kinds = [GYRO] * n_gyro + [MAG_MULTISHOT] * n_multishot
    kinds += [MAG_SINGLE_SHOT] * (n - len(kinds))
    order = rng.permutation(n)
    return {holes[int(i)].hole_id: kinds[k] for k, i in enumerate(order)}


def deliver_collars(
    holes: list[PlannedHole], frame: DeliveryFrame, cfg: SurveyDeliveryConfig
) -> pd.DataFrame:
    """Collar table as the mine surveyor delivers it: SRGI2013 / UTM 50S fixes and ``h``."""
    e, n, h, _ = frame.georeference.mines_to_fix(
        [hole.x for hole in holes], [hole.y for hole in holes], [hole.z for hole in holes]
    )
    by_date = sorted(holes, key=lambda hole: (hole.drilled_on, hole.hole_id))
    n_dgps = round(cfg.dgps_fraction * len(holes))
    dgps = {hole.hole_id for hole in by_date[:n_dgps]}
    rows = []
    for k, hole in enumerate(holes):
        method = DGPS if hole.hole_id in dgps else RTK
        acc_h, acc_v = (
            (cfg.dgps_accuracy_m, cfg.dgps_accuracy_v_m)
            if method == DGPS
            else (cfg.rtk_accuracy_m, cfg.rtk_accuracy_v_m)
        )
        picked_up = end_of_hole(hole, cfg) + timedelta(days=cfg.pickup_lag_days)
        rows.append(
            {
                "hole_id": hole.hole_id,
                "survey_method": method,
                "easting": _f(e[k], 3),
                "northing": _f(n[k], 3),
                "ellipsoidal_height_m": _f(h[k], 3),
                "epoch": _f(decimal_year(picked_up), 4),
                "accuracy_m": _f(acc_h, 3),
                "accuracy_v_m": _f(acc_v, 3),
                "max_depth": hole.max_depth,
                "hole_type": hole.hole_type,
                "drilled_on": hole.drilled_on.isoformat(),
                "precollar_m": hole.precollar_m,
                "plan_azimuth": hole.plan_azimuth,
                "plan_dip": hole.plan_dip,
            }
        )
    return pd.DataFrame(rows)


def _random_direction(rng: np.random.Generator) -> np.ndarray:
    v = rng.normal(size=3)
    return np.asarray(v / np.linalg.norm(v), dtype=float)


def deliver_surveys(
    holes: list[PlannedHole],
    frame: DeliveryFrame,
    cfg: SurveyDeliveryConfig,
    geology: GeologyModel,
    rng: np.random.Generator,
) -> SurveyDelivery:
    """Survey table in each instrument's own north reference, and the disturbed stations."""
    instruments = assign_instruments(holes, cfg, rng)
    site, geomagnetic = frame.georeference, frame.geomagnetic
    rows: list[dict[str, Any]] = []
    disturbed: list[dict[str, Any]] = []
    log_min, log_max = math.log(cfg.disturbance_min_nt), math.log(cfg.disturbance_max_nt)
    for hole in holes:
        kind = instruments[hole.hole_id]
        north = INSTRUMENT_NORTH[kind]
        eoh = end_of_hole(hole, cfg)
        xyz = hole.trace().positions_at(hole.survey_depths)
        alteration = geology.alteration(xyz[:, 0], xyz[:, 1], xyz[:, 2])
        for k, (depth, mine_az, dip) in enumerate(
            zip(hole.survey_depths, hole.survey_azimuths, hole.survey_dips, strict=True)
        ):
            depth, mine_az = float(depth), float(mine_az)
            if kind == MAG_SINGLE_SHOT:
                day = hole.drilled_on + timedelta(days=int(depth // cfg.drill_rate_m_per_day))
            else:
                day = eoh
            true_az = site.mine_to_reference(mine_az, NorthReference.TRUE, None)
            row: dict[str, Any] = {
                "hole_id": hole.hole_id,
                "depth": depth,
                "dip": float(dip),
                "instrument": kind,
                "north_ref": north.value,
                "survey_date": day.isoformat(),
                "declination_applied": "",
                "mag_field_nt": "",
                "mag_dip_deg": "",
            }
            if north is NorthReference.TRUE:
                row["azimuth"] = _f(true_az % 360.0, 2)
                rows.append(row)
                continue
            reference = geomagnetic.at(day)
            vector = np.zeros(3)
            magnitude = 0.0
            if alteration[k] == POT and rng.random() < cfg.disturbance_probability:
                magnitude = math.exp(rng.uniform(log_min, log_max))
                vector = magnitude * _random_direction(rng)
            seen = apparent_field(reference, (float(vector[0]), float(vector[1]), float(vector[2])))
            measured_f = _f(seen.total_field_nt + rng.normal(0.0, cfg.field_noise_nt), 0)
            measured_dip = _f(seen.inclination_deg + rng.normal(0.0, cfg.dip_noise_deg), 2)
            row["azimuth"] = _f(magnetic_reading(true_az, seen.declination_deg), 2)
            row["declination_applied"] = _f(reference.declination_deg, 3)
            row["mag_field_nt"] = measured_f
            row["mag_dip_deg"] = measured_dip
            rows.append(row)
            if magnitude > 0.0:
                error = (seen.declination_deg - reference.declination_deg + 180.0) % 360.0 - 180.0
                departure = field_departure(
                    float(measured_f), float(measured_dip), reference, frame.qc_limits
                )
                disturbed.append(
                    {
                        "hole_id": hole.hole_id,
                        "depth": depth,
                        "instrument": kind,
                        "north_ref": north.value,
                        "xyz": [round(float(v), 2) for v in xyz[k]],
                        "disturbance_nt": round(magnitude, 1),
                        "azimuth_error_deg": round(error, 3),
                        "detectable": departure.disturbed,
                    }
                )
    columns = [
        "hole_id",
        "depth",
        "azimuth",
        "dip",
        "instrument",
        "north_ref",
        "survey_date",
        "declination_applied",
        "mag_field_nt",
        "mag_dip_deg",
    ]
    return SurveyDelivery(pd.DataFrame(rows, columns=columns), disturbed, instruments)
