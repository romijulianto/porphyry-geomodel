"""Reads the six drillhole CSV tables into the domain database (``DrillholeRepository``)."""

from datetime import date
from pathlib import Path

import pandas as pd

from porphyry_geomodel.domain.core_records import (
    AlterationInterval,
    CoreRun,
    DensityMeasurement,
    MultiElement,
    SequentialCopper,
)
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


def _read_optional(path: Path) -> pd.DataFrame | None:
    """A table that older datasets do not have."""
    return _read(path) if path.exists() else None


def _opt(row: dict[str, str], name: str, default: str = "") -> str:
    return row.get(name, default)


def _date(text: str) -> date | None:
    return date.fromisoformat(text) if text else None


def _float_or_none(text: str) -> float | None:
    return float(text) if text.strip() else None


def _assay_value(raw: str, flag: str | None) -> tuple[float | None, ValueFlag]:
    """One assay cell; an explicit flag column (curated tables) wins over the cell syntax."""
    value, parsed = parse_assay_cell(raw)
    if not flag:
        return value, parsed
    if flag == ValueFlag.MISSING.value or raw.strip() == "":
        return None, ValueFlag.MISSING
    return float(raw), ValueFlag(flag)


class CsvDrillholeRepository:
    """Loads the drillhole CSV tables.

    ``collar``, ``survey``, ``assay``, ``lithology``, ``qc`` and ``crm`` are required; ``alteration``,
    ``recovery``, ``density``, ``seqcu`` and ``multielement`` are read when present. Optional
    columns (RC pre-collar, planned orientation, laboratory fields) may be missing from older files.
    """

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def load(self) -> DrillholeDatabase:
        """Read every table without assuming integrity."""
        d = self._dir
        collars = tuple(
            Collar(
                hole_id=r["hole_id"],
                x=float(r["x_mine"]),
                y=float(r["y_mine"]),
                z=float(r["z_rl"]),
                max_depth=float(r["max_depth"]),
                hole_type=r["hole_type"],
                drilled_on=_date(r["drilled_on"]),
                precollar_m=float(_opt(r, "precollar_m", "0") or 0.0),
                plan_azimuth=_float_or_none(_opt(r, "plan_azimuth")),
                plan_dip=_float_or_none(_opt(r, "plan_dip")),
                survey_confidence=_opt(r, "survey_confidence", "HIGH") or "HIGH",
            )
            for r in _read(d / "collar.csv").to_dict("records")
        )
        surveys = tuple(
            SurveyStation(
                r["hole_id"],
                float(r["depth"]),
                float(r["azimuth"]),
                float(r["dip"]),
                _opt(r, "source", "measured") or "measured",
            )
            for r in _read(d / "survey.csv").to_dict("records")
        )
        assays: list[Assay] = []
        assay_table = _read(d / "assay.csv")
        flagged = {"cu_flag", "au_flag"} <= set(assay_table.columns)
        for r in assay_table.to_dict("records"):
            cu, cu_flag = _assay_value(r["cu_pct"], r["cu_flag"] if flagged else None)
            au, au_flag = _assay_value(r["au_ppm"], r["au_flag"] if flagged else None)
            assays.append(
                Assay(
                    r["hole_id"],
                    float(r["from_m"]),
                    float(r["to_m"]),
                    r["sample_id"],
                    cu,
                    au,
                    r["batch_id"],
                    cu_flag,
                    au_flag,
                    _opt(r, "lab_method"),
                    _opt(r, "certificate_no"),
                    _date(_opt(r, "received_on")),
                    _date(_opt(r, "reported_on")),
                    _opt(r, "sample_status", "ASSAYED") or "ASSAYED",
                    _opt(r, "qc_status", "accepted") or "accepted",
                )
            )
        lithologies = tuple(
            LithologyInterval(
                r["hole_id"], float(r["from_m"]), float(r["to_m"]), r["lith_code"], r["weathering"]
            )
            for r in _read(d / "lithology.csv").to_dict("records")
        )
        qc_samples = tuple(
            QcSample(
                sample_id=r["sample_id"],
                batch_id=r["batch_id"],
                qc_type=QcType(r["qc_type"]),
                cu_pct=parse_assay_cell(r["cu_pct"])[0],
                au_ppm=parse_assay_cell(r["au_ppm"])[0],
                crm_id=r["crm_id"] or None,
                parent_sample_id=r["parent_sample_id"] or None,
                preceding_sample_id=r["preceding_sample_id"] or None,
                duplicate_type=_opt(r, "duplicate_type") or None,
            )
            for r in _read(d / "qc.csv").to_dict("records")
        )
        crms = tuple(
            Crm(
                r["crm_id"],
                float(r["cu_cert"]),
                float(r["cu_sd"]),
                float(r["au_cert"]),
                float(r["au_sd"]),
            )
            for r in _read(d / "crm.csv").to_dict("records")
        )
        return DrillholeDatabase(
            collars,
            surveys,
            tuple(assays),
            lithologies,
            qc_samples,
            crms,
            *self._extra_tables(),
        )

    def _extra_tables(
        self,
    ) -> tuple[
        tuple[AlterationInterval, ...],
        tuple[CoreRun, ...],
        tuple[DensityMeasurement, ...],
        tuple[SequentialCopper, ...],
        tuple[MultiElement, ...],
    ]:
        d = self._dir
        alteration = _read_optional(d / "alteration.csv")
        recovery = _read_optional(d / "recovery.csv")
        density = _read_optional(d / "density.csv")
        seqcu = _read_optional(d / "seqcu.csv")
        multi = _read_optional(d / "multielement.csv")
        return (
            ()
            if alteration is None
            else tuple(
                AlterationInterval(
                    r["hole_id"], float(r["from_m"]), float(r["to_m"]), r["alt_code"]
                )
                for r in alteration.to_dict("records")
            ),
            ()
            if recovery is None
            else tuple(
                CoreRun(
                    r["hole_id"],
                    float(r["from_m"]),
                    float(r["to_m"]),
                    float(r["recovery_pct"]),
                    float(r["rqd_pct"]),
                )
                for r in recovery.to_dict("records")
            ),
            ()
            if density is None
            else tuple(
                DensityMeasurement(
                    r["hole_id"],
                    float(r["from_m"]),
                    float(r["to_m"]),
                    float(r["density_t_m3"]),
                    r["method"],
                )
                for r in density.to_dict("records")
            ),
            ()
            if seqcu is None
            else tuple(
                SequentialCopper(
                    r["sample_id"],
                    float(r["cu_t_pct"]),
                    float(r["cu_as_pct"]),
                    float(r["cu_cn_pct"]),
                )
                for r in seqcu.to_dict("records")
            ),
            ()
            if multi is None
            else tuple(
                MultiElement(r["sample_id"], float(r["mo_ppm"]), float(r["s_pct"]))
                for r in multi.to_dict("records")
            ),
        )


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
