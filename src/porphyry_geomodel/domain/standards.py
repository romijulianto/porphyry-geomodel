"""Data standards as code: the layer naming convention, code lists and what a layer must carry.

Layer names follow ``<theme>_<subject>_<geom>`` in lowercase snake case. ``geom`` is ``pt``
(points), ``ln`` (lines), ``pl`` (polygons) or ``tbl`` (no geometry); ``3d`` is appended to a
geometry suffix when the geometry carries Z (``dh_trace_ln3d``).
"""

import re
from collections import Counter
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

NAME_PATTERN = re.compile(
    r"^(?P<theme>[a-z]+)_(?P<subject>[a-z][a-z0-9]*(?:_[a-z][a-z0-9]*)*)_(?P<geom>pt|ln|pl|tbl)(?P<z>3d)?$"
)
RESERVED_TABLES = frozenset({"meta_layer"})
GEOMETRY_BY_SUFFIX = {"pt": "Point", "ln": "LineString", "pl": "Polygon"}
METADATA_FIELDS = ("title", "source", "crs_epsg", "created", "synthetic", "license")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
FIELD_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")


class StandardRule(StrEnum):
    """One identifier per rule so reports and tests can refer to it."""

    NAME_PATTERN = "STD-NAME"
    THEME = "STD-THEME"
    GEOMETRY = "STD-GEOM"
    REQUIRED_FIELD = "STD-FIELD"
    FIELD_NAME = "STD-FIELDNAME"
    CODE_VALUE = "STD-CODE"
    CRS_DECLARED = "STD-CRS-DECLARED"
    CRS_ALLOWED = "STD-CRS-ALLOWED"
    METADATA = "STD-META"
    PRIMARY_KEY = "STD-PK"
    VERTICAL_DATUM = "STD-VDATUM"


@dataclass(frozen=True)
class StandardViolation:
    """One broken rule on one layer."""

    rule: StandardRule
    layer: str
    message: str


@dataclass(frozen=True)
class CodeEntry:
    """One entry of a code list."""

    code: str
    description: str


@dataclass(frozen=True)
class Theme:
    """A data theme and the CRS codes its layers may use."""

    theme: str
    description: str
    allowed_epsg: tuple[int, ...]


@dataclass(frozen=True)
class FieldSpec:
    """A required attribute of a layer, optionally bound to a code list."""

    layer: str
    field: str
    code_list: str | None = None


@dataclass(frozen=True)
class Standards:
    """The complete convention: themes, code lists and required fields per layer."""

    themes: Mapping[str, Theme]
    lists: Mapping[str, tuple[CodeEntry, ...]]
    fields: tuple[FieldSpec, ...] = field(default_factory=tuple)
    keys: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def codes(self, list_name: str) -> frozenset[str]:
        """The valid codes of a list."""
        return frozenset(e.code for e in self.lists[list_name])

    def required_fields(self, layer: str) -> tuple[FieldSpec, ...]:
        """Required attributes of a layer (empty for layers the standard does not describe)."""
        return tuple(f for f in self.fields if f.layer == layer)


def duplicate_keys[K: Hashable](keys: Iterable[K]) -> list[K]:
    """The key values that occur more than once, in first-seen order.

    A key with a missing part never conflicts (SQL ``NULL`` is not equal to ``NULL``), so callers
    drop such keys first. The same rule serves the standards check and the PostGIS parity test.
    """
    counts = Counter(keys)
    return [key for key, n in counts.items() if n > 1]


@dataclass(frozen=True)
class ParsedName:
    """The parts of a standard layer name."""

    theme: str
    subject: str
    geom: str
    is_3d: bool


def parse_layer_name(name: str) -> ParsedName | None:
    """Split a layer name; ``None`` if it does not follow the convention."""
    m = NAME_PATTERN.match(name)
    if m is None:
        return None
    if m["geom"] == "tbl" and m["z"]:
        return None
    return ParsedName(m["theme"], m["subject"], m["geom"], bool(m["z"]))


def expected_geometry(parsed: ParsedName) -> tuple[str | None, bool]:
    """Base OGC geometry name (``None`` for tables) and whether Z is expected."""
    return GEOMETRY_BY_SUFFIX.get(parsed.geom), parsed.is_3d


def base_geometry(geometry_type: str) -> tuple[str, bool]:
    """Split an OGC type such as ``Multi Polygon Z`` or ``LineString Z`` into (family, has_z)."""
    text = geometry_type.replace(" ", "").upper()
    has_z = text.endswith("Z")
    text = text.removesuffix("Z").removeprefix("MULTI")
    families = {"POINT": "Point", "LINESTRING": "LineString", "POLYGON": "Polygon"}
    return families.get(text, text.title()), has_z
