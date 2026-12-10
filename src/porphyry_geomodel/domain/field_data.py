"""Field-data template and record validation (UC-7): pure rules, no I/O.

The template describes three point layers collected in the field (outcrop observations,
rock-chip samples and soil samples). Which attributes are required and which code list a column
uses is also stated in the standards (``layer_fields.csv``); a test keeps the two in step.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from porphyry_geomodel.domain.standards import Standards


class Kind(StrEnum):
    """Storage type of a template column."""

    TEXT = "text"
    DATE = "date"
    REAL = "real"
    INT = "int"


@dataclass(frozen=True)
class ColumnSpec:
    """One attribute of a field layer."""

    name: str
    kind: Kind = Kind.TEXT
    title: str = ""
    required: bool = False
    code_list: str | None = None
    fixed: str | None = None  # the only accepted code (e.g. a soil layer takes SOIL samples)
    minimum: float | None = None
    maximum: float | None = None

    def allowed(self, standards: Standards) -> tuple[str, ...] | None:
        """The accepted codes, or ``None`` when the column is not code-listed."""
        if self.code_list is None:
            return None
        if self.fixed is not None:
            return (self.fixed,)
        return tuple(sorted(standards.codes(self.code_list)))


@dataclass(frozen=True)
class FieldLayerSpec:
    """A field layer: name, identifier column and attributes."""

    name: str
    title: str
    id_field: str
    columns: tuple[ColumnSpec, ...]

    def column(self, name: str) -> ColumnSpec:
        """The column called ``name``."""
        return next(c for c in self.columns if c.name == name)


_GEOLOGIST = ColumnSpec("geologist", title="Geologist (initials)")
_NOTES = ColumnSpec("notes", title="Free-text notes")
_DATE = ColumnSpec("observed_on", Kind.DATE, "Observation date (YYYY-MM-DD)", required=True)

FIELD_LAYERS: tuple[FieldLayerSpec, ...] = (
    FieldLayerSpec(
        "field_outcrop_pt",
        "Field outcrop observations",
        "obs_id",
        (
            ColumnSpec("obs_id", title="Observation id", required=True),
            _DATE,
            _GEOLOGIST,
            ColumnSpec("lith_code", title="Lithology", required=True, code_list="lithology"),
            ColumnSpec("alteration", title="Alteration", required=True, code_list="alteration"),
            ColumnSpec("weathering", title="Weathering", required=True, code_list="weathering"),
            ColumnSpec(
                "strike_deg", Kind.INT, "Strike of fabric or vein (deg)", minimum=0, maximum=360
            ),
            ColumnSpec("dip_deg", Kind.INT, "Dip (deg)", minimum=0, maximum=90),
            _NOTES,
        ),
    ),
    FieldLayerSpec(
        "field_rockchip_pt",
        "Field rock-chip samples",
        "sample_id",
        (
            ColumnSpec("sample_id", title="Sample id", required=True),
            ColumnSpec(
                "sample_type",
                title="Sample type",
                required=True,
                code_list="sample_type",
                fixed="ROCK_CHIP",
            ),
            _DATE,
            _GEOLOGIST,
            ColumnSpec("lith_code", title="Lithology", required=True, code_list="lithology"),
            ColumnSpec("alteration", title="Alteration", required=True, code_list="alteration"),
            ColumnSpec("mineralisation", title="Visible mineralisation"),
            _NOTES,
        ),
    ),
    FieldLayerSpec(
        "field_soil_pt",
        "Field soil samples",
        "sample_id",
        (
            ColumnSpec("sample_id", title="Sample id", required=True),
            ColumnSpec(
                "sample_type",
                title="Sample type",
                required=True,
                code_list="sample_type",
                fixed="SOIL",
            ),
            _DATE,
            _GEOLOGIST,
            ColumnSpec(
                "depth_cm", Kind.REAL, "Sample depth (cm)", required=True, minimum=0, maximum=200
            ),
            ColumnSpec("horizon", title="Soil horizon (A, B or C)"),
            _NOTES,
        ),
    ),
)

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


@dataclass(frozen=True)
class FieldRecord:
    """One record as read from a field GeoPackage, before validation (WGS 84 coordinates)."""

    layer: str
    row: int
    attributes: Mapping[str, object]
    lon: float | None
    lat: float | None


def layer_spec(name: str) -> FieldLayerSpec:
    """The specification of a field layer; ``KeyError`` for an unknown name."""
    for spec in FIELD_LAYERS:
        if spec.name == name:
            return spec
    raise KeyError(name)


def _blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip() == ""


def parse_iso_date(text: str) -> date | None:
    """A real calendar date written as YYYY-MM-DD, else ``None``."""
    match = _ISO.match(text)
    if match is None:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _check_number(col: ColumnSpec, value: object) -> str | None:
    try:
        number = float(str(value))
    except ValueError:
        return f"{col.name} '{value}' is not a number"
    if not math.isfinite(number):
        return f"{col.name} is not a finite number"
    if col.kind is Kind.INT and number != int(number):
        return f"{col.name} {number:g} is not a whole number"
    if col.minimum is not None and number < col.minimum:
        return f"{col.name} {number:g} is below {col.minimum:g}"
    if col.maximum is not None and number > col.maximum:
        return f"{col.name} {number:g} is above {col.maximum:g}"
    return None


def validate_record(record: FieldRecord, standards: Standards, today: date) -> list[str]:
    """Reasons why a record is rejected (empty list = valid).

    Checks required attributes, code-list values, ISO calendar dates (not in the future), numeric
    ranges and a usable WGS 84 position.
    """
    spec = layer_spec(record.layer)
    reasons: list[str] = []
    for col in spec.columns:
        value = record.attributes.get(col.name)
        if _blank(value):
            if col.required:
                reasons.append(f"required field '{col.name}' is empty")
            continue
        text = str(value).strip()
        allowed = col.allowed(standards)
        if allowed is not None and text not in allowed:
            reasons.append(f"{col.name} '{text}' is not in code list {col.code_list}")
        if col.kind is Kind.DATE:
            parsed = parse_iso_date(text)
            if parsed is None:
                reasons.append(f"{col.name} '{text}' is not an ISO date (YYYY-MM-DD)")
            elif parsed > today:
                reasons.append(f"{col.name} {text} is in the future")
        elif col.kind in (Kind.REAL, Kind.INT):
            problem = _check_number(col, value)
            if problem:
                reasons.append(problem)
    reasons.extend(_position_problems(record))
    return reasons


def _position_problems(record: FieldRecord) -> list[str]:
    lon, lat = record.lon, record.lat
    if lon is None or lat is None or not (math.isfinite(lon) and math.isfinite(lat)):
        return ["no position"]
    if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
        return [f"position {lon:.5f}, {lat:.5f} is outside the WGS 84 range"]
    if lon == 0.0 and lat == 0.0:
        return ["position 0, 0 (no GPS fix)"]
    return []
