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


def _assay_value(raw: str, flag: str | None) -> tuple[float | None, ValueFlag]:
    """One assay cell; an explicit flag column (curated tables) wins over the cell syntax."""
    value, parsed = parse_assay_cell(raw)
    if not flag:
        return value, parsed
    if flag == ValueFlag.MISSING.value or raw.strip() == "":
        return None, ValueFlag.MISSING
    return float(raw), ValueFlag(flag)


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
        assay_table = _read(d / "assay.csv")
        flagged = {"cu_flag", "au_flag"} <= set(assay_table.columns)
        for r in assay_table.itertuples(index=False):
            cu, cu_flag = _assay_value(r.cu_pct, r.cu_flag if flagged else None)
            au, au_flag = _assay_value(r.au_ppm, r.au_flag if flagged else None)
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


class CuratedDataMissingError(FileNotFoundError):
    """The curated drillhole tables have not been written yet."""


class CuratedCsvRepository(CsvDrillholeRepository):
    """The curated tables written by ``pgm curate`` (same layout as the raw ones, plus flags).

    Everything that publishes the project database (GeoPackage, PostGIS) reads this repository, so
    the published records are the curated ones and never the raw, defective ones.
    """

    def __init__(self, directory: Path) -> None:
        """``directory`` is the folder that ``CsvCurationStore`` writes the curated tables to."""
        super().__init__(directory)
        self._directory = directory

    def load(self) -> DrillholeDatabase:
        """Read the curated tables, or explain how to produce them."""
        if not (self._directory / "assay.csv").exists():
            raise CuratedDataMissingError(
                f"curated drillhole database not found in {self._directory}: "
                "run 'pgm curate' first (the project database publishes the curated data)"
            )
        return super().load()
