"""Reads the six drillhole CSV tables into the domain database (``DrillholeRepository``)."""

from datetime import date
from pathlib import Path

import pandas as pd

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    LithologyInterval,
    SurveyStation,
    ValueFlag,
)
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType

SENTINELS = {-99.0, -999.0, -9999.0}


def parse_assay_cell(raw: str) -> tuple[float | None, ValueFlag]:
    """Parse one laboratory cell: number, ``<DL`` string, sentinel (-99) or empty."""
    text = raw.strip()
    if text == "":
        return None, ValueFlag.MISSING
    if text.startswith("<"):
        try:
            return float(text[1:]), ValueFlag.BELOW_DETECTION
        except ValueError:
            return None, ValueFlag.MISSING
    try:
        value = float(text)
    except ValueError:
        return None, ValueFlag.MISSING
    if value in SENTINELS:
        return None, ValueFlag.SENTINEL
    return value, ValueFlag.OK


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


class CsvDrillholeRepository:
    """Loads ``collar``, ``survey``, ``assay``, ``lithology``, ``qc`` and ``crm`` CSV files."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def load(self) -> DrillholeDatabase:
        """Read every table without assuming integrity."""
        d = self._dir
        collars = tuple(
            Collar(
                hole_id=r.hole_id,
                x=float(r.x_mine),
                y=float(r.y_mine),
                z=float(r.z_rl),
                max_depth=float(r.max_depth),
                hole_type=r.hole_type,
                drilled_on=date.fromisoformat(r.drilled_on) if r.drilled_on else None,
            )
            for r in _read(d / "collar.csv").itertuples(index=False)
        )
        surveys = tuple(
            SurveyStation(r.hole_id, float(r.depth), float(r.azimuth), float(r.dip))
            for r in _read(d / "survey.csv").itertuples(index=False)
        )
        assays: list[Assay] = []
        for r in _read(d / "assay.csv").itertuples(index=False):
            cu, cu_flag = parse_assay_cell(r.cu_pct)
            au, au_flag = parse_assay_cell(r.au_ppm)
            assays.append(
                Assay(
                    r.hole_id,
                    float(r.from_m),
                    float(r.to_m),
                    r.sample_id,
                    cu,
                    au,
                    r.batch_id,
                    cu_flag,
                    au_flag,
                )
            )
        lithologies = tuple(
            LithologyInterval(r.hole_id, float(r.from_m), float(r.to_m), r.lith_code, r.weathering)
            for r in _read(d / "lithology.csv").itertuples(index=False)
        )
        qc_samples = tuple(
            QcSample(
                sample_id=r.sample_id,
                batch_id=r.batch_id,
                qc_type=QcType(r.qc_type),
                cu_pct=parse_assay_cell(r.cu_pct)[0],
                au_ppm=parse_assay_cell(r.au_ppm)[0],
                crm_id=r.crm_id or None,
                parent_sample_id=r.parent_sample_id or None,
                preceding_sample_id=r.preceding_sample_id or None,
            )
            for r in _read(d / "qc.csv").itertuples(index=False)
        )
        crms = tuple(
            Crm(r.crm_id, float(r.cu_cert), float(r.cu_sd), float(r.au_cert), float(r.au_sd))
            for r in _read(d / "crm.csv").itertuples(index=False)
        )
        return DrillholeDatabase(collars, surveys, tuple(assays), lithologies, qc_samples, crms)
