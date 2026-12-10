"""Use case: validate a returned field GeoPackage and load the valid records into the project.

Records are checked against the field standards (``domain.field_data``), the project area and
duplicate identifiers; valid ones are reprojected from WGS 84 to the project UTM CRS and appended
to the ``field_*_pt`` layers of the project GeoPackage, invalid ones are reported with reasons.
"""

import csv
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from io import StringIO
from pathlib import Path
from typing import Protocol

import numpy as np

from porphyry_geomodel.application.gis_model import LayerData, wkt_point
from porphyry_geomodel.application.gis_ports import (
    GeographicConverter,
    LayerPublisher,
    ReportFileSink,
)
from porphyry_geomodel.domain.field_data import (
    FIELD_LAYERS,
    FieldLayerSpec,
    FieldRecord,
    Kind,
    validate_record,
)
from porphyry_geomodel.domain.standards import Standards

REPORT_NAME = "field_import_report.md"
REJECTED_NAME = "field_rejected.csv"


class FieldRecordSource(Protocol):
    """Reads the records of a returned field dataset."""

    def read(self, path: Path) -> list[FieldRecord]:
        """Every record of every known field layer in the file."""
        ...


class ProjectFieldStore(Protocol):
    """Gives access to field layers already loaded in the project."""

    def existing(self, layer: str) -> LayerData | None:
        """The layer as loaded so far, or ``None`` when it does not exist yet."""
        ...


@dataclass(frozen=True)
class RejectedRecord:
    """A record that was not loaded and why."""

    layer: str
    row: int
    record_id: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ImportResult:
    """Counts per layer and the rejected records."""

    source: Path
    accepted: dict[str, int]
    rejected: tuple[RejectedRecord, ...]
    total: dict[str, int] = field(default_factory=dict)

    @property
    def n_accepted(self) -> int:
        """Valid records loaded."""
        return sum(self.accepted.values())

    def rejected_csv(self) -> str:
        """The rejected records as CSV text."""
        out = StringIO(newline="")
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["layer", "row", "record_id", "reasons"])
        for r in self.rejected:
            writer.writerow([r.layer, r.row, r.record_id, "; ".join(r.reasons)])
        return out.getvalue()

    def report_markdown(self) -> str:
        """Human-readable import report."""
        lines = [
            "# Field import report",
            "",
            f"Source: `{self.source.name}`",
            "",
            "| Layer | Records | Loaded | Rejected |",
            "|---|---|---|---|",
        ]
        for name, total in self.total.items():
            ok = self.accepted.get(name, 0)
            lines.append(f"| {name} | {total} | {ok} | {total - ok} |")
        lines += ["", f"Loaded {self.n_accepted} record(s), rejected {len(self.rejected)}.", ""]
        if self.rejected:
            lines += [
                "## Rejected records",
                "",
                "| Layer | Row | Id | Reasons |",
                "|---|---|---|---|",
            ]
            lines += [
                f"| {r.layer} | {r.row} | {r.record_id or '(none)'} | {'; '.join(r.reasons)} |"
                for r in self.rejected
            ]
        return "\n".join(lines) + "\n"


def _cast(kind: Kind, value: object) -> object:
    if (
        value is None
        or (isinstance(value, float) and math.isnan(value))
        or str(value).strip() == ""
    ):
        return None
    if kind is Kind.INT:
        return int(float(str(value)))
    if kind is Kind.REAL:
        return float(str(value))
    return str(value).strip()


def _append(
    spec: FieldLayerSpec,
    existing: LayerData | None,
    rows: Sequence[dict[str, object]],
    eastings: Sequence[float],
    northings: Sequence[float],
    epsg: int,
    synthetic: bool,
    source: str,
) -> LayerData:
    old_n = existing.n_features if existing is not None else 0
    columns: dict[str, list[object]] = {}
    for col in spec.columns:
        previous = list(existing.columns.get(col.name, [None] * old_n)) if existing else []
        columns[col.name] = previous + [row.get(col.name) for row in rows]
    geometries = list(existing.geometries or []) if existing else []
    geometries += [wkt_point(e, n) for e, n in zip(eastings, northings, strict=True)]
    return LayerData(
        name=spec.name,
        geometry_type="Point",
        epsg=epsg,
        columns=columns,
        geometries=geometries,
        title=spec.title,
        source=source if existing is None else existing.source,
        synthetic=synthetic if existing is None else existing.synthetic and synthetic,
    )


class ImportFieldData:
    """Validate and load returned field data; never loads a record that fails a check."""

    def __init__(
        self,
        source: FieldRecordSource,
        store: ProjectFieldStore,
        publisher: LayerPublisher,
        converter: GeographicConverter,
        standards: Standards,
        sink: ReportFileSink,
        project_centre_utm: tuple[float, float],
        max_distance_m: float,
    ) -> None:
        """``max_distance_m`` bounds the accepted distance from the project centre."""
        self._source, self._store, self._publisher = source, store, publisher
        self._conv, self._standards, self._sink = converter, standards, sink
        self._centre, self._max_distance = project_centre_utm, max_distance_m

    def execute(self, path: Path, today: date, *, synthetic: bool, origin: str) -> ImportResult:
        """Read ``path``, load the valid records, write the report and rejected-records file."""
        records = self._source.read(path)
        known = {spec.name: spec for spec in FIELD_LAYERS}
        total = {spec.name: 0 for spec in FIELD_LAYERS}
        accepted: dict[str, int] = {}
        rejected: list[RejectedRecord] = []
        publish: list[LayerData] = []
        for name, spec in known.items():
            mine = [r for r in records if r.layer == name]
            total[name] = len(mine)
            existing = self._store.existing(name)
            seen = {str(v) for v in (existing.columns.get(spec.id_field, []) if existing else [])}
            good: list[dict[str, object]] = []
            lons: list[float] = []
            lats: list[float] = []
            for rec in mine:
                reasons = validate_record(rec, self._standards, today)
                rid = str(rec.attributes.get(spec.id_field) or "").strip()
                if not reasons:
                    assert rec.lon is not None
                    assert rec.lat is not None
                    e, n = self._conv.wgs84_to_utm(np.array([rec.lon]), np.array([rec.lat]))
                    distance = math.hypot(
                        float(e[0]) - self._centre[0], float(n[0]) - self._centre[1]
                    )
                    if distance > self._max_distance:
                        reasons.append(
                            f"position is {distance / 1000:.1f} km from the project, "
                            f"limit {self._max_distance / 1000:.1f} km"
                        )
                if not reasons and rid in seen:
                    reasons.append(f"{spec.id_field} '{rid}' is already loaded or repeated")
                if reasons:
                    rejected.append(RejectedRecord(name, rec.row, rid, tuple(reasons)))
                    continue
                seen.add(rid)
                good.append(
                    {c.name: _cast(c.kind, rec.attributes.get(c.name)) for c in spec.columns}
                )
                assert rec.lon is not None
                assert rec.lat is not None
                lons.append(rec.lon)
                lats.append(rec.lat)
            accepted[name] = len(good)
            if good:
                east, north = self._conv.wgs84_to_utm(np.array(lons), np.array(lats))
                publish.append(
                    _append(
                        spec,
                        existing,
                        good,
                        [float(v) for v in east],
                        [float(v) for v in north],
                        self._conv.utm_epsg,
                        synthetic,
                        origin,
                    )
                )
        if publish:
            self._publisher.publish(publish)
        result = ImportResult(path, accepted, tuple(rejected), total)
        self._sink.write(REPORT_NAME, result.report_markdown())
        self._sink.write(REJECTED_NAME, result.rejected_csv())
        return result
