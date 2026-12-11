"""Reads the drillhole CSV tables into the domain database (``DrillholeRepository``).

Raw tables as ``pgm synth`` writes them are the deliveries of the field (spec 004): collars on
SRGI2013 / UTM 50S with ellipsoidal heights, downhole readings in the north reference of their
instrument. They are converted to the mine grid on load through a ``RawGeoreference``, so every
use case downstream receives mine-grid positions, reduced levels and mine-grid azimuths. Curated
tables (and older files) are already on the mine grid and need no georeference.
"""

from collections import defaultdict, deque
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd

from porphyry_geomodel.application.geodesy_ports import RawGeoreference
from porphyry_geomodel.domain.assay_store import (
    AnalysisResult,
    Dispatch,
    ResultType,
    Sample,
)
from porphyry_geomodel.domain.azimuth import NorthReference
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
from porphyry_geomodel.domain.georeference import CollarPosition
from porphyry_geomodel.domain.qc_records import Crm, QcSample, QcType

SENTINELS = {-99.0, -999.0, -9999.0}


class GeoreferenceMissingError(ValueError):
    """Delivered (not mine-grid) tables were read without the site georeference."""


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


def _collar(r: dict[str, str], position: CollarPosition | None) -> Collar:
    """One collar row; ``position`` is the mine-grid position derived from a delivered fix."""
    if position is None:
        x, y, z = float(r["x_mine"]), float(r["y_mine"]), float(r["z_rl"])
        undulation = _float_or_none(_opt(r, "geoid_n_m"))
    else:
        x, y, z, undulation = position.x, position.y, position.rl, position.undulation_m
    return Collar(
        hole_id=r["hole_id"],
        x=x,
        y=y,
        z=z,
        max_depth=float(r["max_depth"]),
        hole_type=r["hole_type"],
        drilled_on=_date(r["drilled_on"]),
        precollar_m=float(_opt(r, "precollar_m", "0") or 0.0),
        plan_azimuth=_float_or_none(_opt(r, "plan_azimuth")),
        plan_dip=_float_or_none(_opt(r, "plan_dip")),
        survey_confidence=_opt(r, "survey_confidence", "HIGH") or "HIGH",
        survey_method=_opt(r, "survey_method"),
        easting=_float_or_none(_opt(r, "easting")),
        northing=_float_or_none(_opt(r, "northing")),
        ellipsoidal_height_m=_float_or_none(_opt(r, "ellipsoidal_height_m")),
        geoid_undulation_m=undulation,
        survey_epoch=_float_or_none(_opt(r, "epoch")),
        accuracy_m=_float_or_none(_opt(r, "accuracy_m")),
        accuracy_v_m=_float_or_none(_opt(r, "accuracy_v_m")),
    )


def _assay_value(raw: str, flag: str | None) -> tuple[float | None, ValueFlag]:
    """One assay cell; an explicit flag column (curated tables) wins over the cell syntax."""
    value, parsed = parse_assay_cell(raw)
    if not flag:
        return value, parsed
    if flag == ValueFlag.MISSING.value:
        return None, ValueFlag.MISSING
    if raw.strip() == "":  # a held-out value keeps its flag (quarantined, sentinel)
        return None, ValueFlag(flag)
    return float(raw), ValueFlag(flag)


class CsvDrillholeRepository:
    """Loads the drillhole CSV tables.

    ``collar``, ``survey``, ``assay``, ``lithology``, ``qc`` and ``crm`` are required; ``alteration``,
    ``recovery``, ``density``, ``seqcu`` and ``multielement`` are read when present. Optional
    columns (RC pre-collar, planned orientation, laboratory fields) may be missing from older files.
    """

    def __init__(self, directory: Path, georeference: RawGeoreference | None = None) -> None:
        """``georeference`` converts delivered collars and readings; mine-grid files need none."""
        self._dir = directory
        self._georef = georeference

    def _require_georeference(self, table: str) -> RawGeoreference:
        if self._georef is None:
            raise GeoreferenceMissingError(
                f"{table}.csv in {self._dir} is not on the mine grid (delivered collars or "
                "readings in their own north reference): load it with the site georeference"
            )
        return self._georef

    def _collars(self) -> tuple[Collar, ...]:
        rows: list[dict[str, str]] = _read(self._dir / "collar.csv").to_dict("records")
        positions: Sequence[CollarPosition | None]
        if rows and "x_mine" not in rows[0]:
            georef = self._require_georeference("collar")
            positions = georef.collars_to_mine(
                [float(r["easting"]) for r in rows],
                [float(r["northing"]) for r in rows],
                [float(r["ellipsoidal_height_m"]) for r in rows],
            )
        else:
            positions = [None] * len(rows)
        return tuple(_collar(r, p) for r, p in zip(rows, positions, strict=True))

    def _surveys(self) -> tuple[SurveyStation, ...]:
        out: list[SurveyStation] = []
        for r in _read(self._dir / "survey.csv").to_dict("records"):
            reading = float(r["azimuth"])
            ref = NorthReference(_opt(r, "north_ref", "MINE") or "MINE")
            declination = _float_or_none(_opt(r, "declination_applied"))
            if ref is NorthReference.MINE:
                azimuth = reading
                raw = _float_or_none(_opt(r, "azimuth_raw"))
                raw_ref = _opt(r, "north_ref_raw") or "MINE"
            else:
                georef = self._require_georeference("survey")
                azimuth = georef.azimuth_to_mine(reading, ref, declination)
                raw, raw_ref = reading, ref.value
            out.append(
                SurveyStation(
                    r["hole_id"],
                    float(r["depth"]),
                    azimuth,
                    float(r["dip"]),
                    _opt(r, "source", "measured") or "measured",
                    instrument=_opt(r, "instrument"),
                    north_ref_raw=raw_ref,
                    azimuth_raw=reading if raw is None else raw,
                    survey_date=_date(_opt(r, "survey_date")),
                    declination_applied=declination,
                    mag_field_nt=_float_or_none(_opt(r, "mag_field_nt")),
                    mag_dip_deg=_float_or_none(_opt(r, "mag_dip_deg")),
                )
            )
        return tuple(out)

    def load(self) -> DrillholeDatabase:
        """Read every table without assuming integrity."""
        d = self._dir
        collars = self._collars()
        surveys = self._surveys()
        samples, dispatches, results = self._store_records()
        assays = (
            self._flat_assays()
            if (d / "assay.csv").exists()
            else _originals(samples, dispatches, results)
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
            assays,
            lithologies,
            qc_samples,
            crms,
            *self._extra_tables(),
            samples=samples,
            dispatches=dispatches,
            results=results,
        )

    def _flat_assays(self) -> tuple[Assay, ...]:
        """The one-row-per-sample layout: older files, and the curated best-value table."""
        assay_table = _read(self._dir / "assay.csv")
        flagged = {"cu_flag", "au_flag"} <= set(assay_table.columns)
        assays: list[Assay] = []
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
                    _opt(r, "cu_result_id"),
                    _opt(r, "au_result_id"),
                    _opt(r, "cu_source", "original") or "original",
                    _opt(r, "au_source", "original") or "original",
                )
            )
        return tuple(assays)

    def _store_records(
        self,
    ) -> tuple[tuple[Sample, ...], tuple[Dispatch, ...], tuple[AnalysisResult, ...]]:
        """The normalised store, when the directory has one (``sample``, ``dispatch``, ``result``)."""
        sample = _read_optional(self._dir / "sample.csv")
        dispatch = _read_optional(self._dir / "dispatch.csv")
        result = _read_optional(self._dir / "result.csv")
        if sample is None or dispatch is None or result is None:
            return (), (), ()
        samples = tuple(
            Sample(
                r["hole_id"],
                float(r["from_m"]),
                float(r["to_m"]),
                r["sample_id"],
                r["sample_status"] or "ASSAYED",
            )
            for r in sample.to_dict("records")
        )
        dispatches = tuple(
            Dispatch(
                r["sample_id"],
                r["batch_id"],
                r["laboratory"],
                r["lab_method"],
                _date(r["dispatched_on"]),
            )
            for r in dispatch.to_dict("records")
        )
        flagged = "value_flag" in result.columns
        results: list[AnalysisResult] = []
        for r in result.to_dict("records"):
            value, flag = _assay_value(r["value"], r["value_flag"] if flagged else None)
            results.append(
                AnalysisResult(
                    result_id=r["result_id"],
                    sample_id=r["sample_id"],
                    element=r["element"],
                    value=value,
                    flag=flag,
                    unit=r["unit"],
                    detection_limit=float(r["detection_limit"]),
                    method=r["method"],
                    batch_id=r["batch_id"],
                    certificate_no=r["certificate_no"],
                    result_type=ResultType(r["result_type"]),
                    received_on=_date(r["received_on"]),
                    reported_on=_date(r["reported_on"]),
                    qc_status=_opt(r, "qc_status", "accepted") or "accepted",
                )
            )
        return samples, dispatches, tuple(results)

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


def _originals(
    samples: tuple[Sample, ...],
    dispatches: tuple[Dispatch, ...],
    results: tuple[AnalysisResult, ...],
) -> tuple[Assay, ...]:
    """The flat one-row-per-sample view of a raw store: the original result of each element.

    Re-assay, umpire and duplicate results are not part of this view (the best-value rule of the
    curation chooses among them). A sample id that occurs twice, which is a delivery defect, is
    paired with its original results in file order.
    """
    originals: dict[tuple[str, str], deque[AnalysisResult]] = defaultdict(deque)
    for r in results:
        if r.result_type is ResultType.ORIGINAL:
            originals[(r.sample_id, r.element)].append(r)
    method = {(d.sample_id, d.batch_id): d.lab_method for d in reversed(dispatches)}
    out: list[Assay] = []
    for s in samples:
        cu = originals[(s.sample_id, "cu")].popleft() if originals[(s.sample_id, "cu")] else None
        au = originals[(s.sample_id, "au")].popleft() if originals[(s.sample_id, "au")] else None
        head = cu or au
        out.append(
            Assay(
                s.hole_id,
                s.from_m,
                s.to_m,
                s.sample_id,
                None if cu is None else cu.value,
                None if au is None else au.value,
                "" if head is None else head.batch_id,
                ValueFlag.MISSING if cu is None else cu.flag,
                ValueFlag.MISSING if au is None else au.flag,
                "" if head is None else method.get((s.sample_id, head.batch_id), ""),
                "" if head is None else head.certificate_no,
                None if head is None else head.received_on,
                None if head is None else head.reported_on,
                s.sample_status,
                "accepted",
                "" if cu is None else cu.result_id,
                "" if au is None else au.result_id,
            )
        )
    return tuple(out)


class CuratedDataMissingError(FileNotFoundError):
    """The curated drillhole tables have not been written yet."""


class CuratedCsvRepository(CsvDrillholeRepository):
    """The curated tables written by ``pgm curate`` (same layout as the raw ones, plus flags).

    Everything that publishes the project database (GeoPackage, PostGIS) reads this repository, so
    the published records are the curated ones and never the raw, defective ones.
    """

    def __init__(self, directory: Path) -> None:
        """``directory`` is the folder that ``CsvCurationStore`` writes the curated tables to."""
        super().__init__(directory, None)
        self._directory = directory

    def load(self) -> DrillholeDatabase:
        """Read the curated tables, or explain how to produce them."""
        if not (self._directory / "assay.csv").exists():
            raise CuratedDataMissingError(
                f"curated drillhole database not found in {self._directory}: "
                "run 'pgm curate' first (the project database publishes the curated data)"
            )
        return super().load()
