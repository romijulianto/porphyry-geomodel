"""Use case: validate a GeoPackage against the data standards (``pgm standards check``)."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from porphyry_geomodel.application.gis_ports import GeoPackageInspector, LayerInfo
from porphyry_geomodel.domain.standards import (
    FIELD_NAME_PATTERN,
    ISO_DATE,
    METADATA_FIELDS,
    RESERVED_TABLES,
    StandardRule,
    Standards,
    StandardViolation,
    base_geometry,
    duplicate_keys,
    expected_geometry,
    parse_layer_name,
)


@dataclass(frozen=True)
class CheckContext:
    """Everything a rule may look at."""

    standards: Standards
    layers: tuple[LayerInfo, ...]
    metadata: dict[str, dict[str, object]]
    distinct_values: Callable[[str, str], set[str]]
    key_values: Callable[[str, tuple[str, ...]], list[tuple[object, ...]]]


class StandardRuleCheck(Protocol):
    """One rule of the convention; new rules are added without touching the use case."""

    rule: StandardRule

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """One violation per broken layer or field."""
        ...


def _v(rule: StandardRule, layer: str, message: str) -> StandardViolation:
    return StandardViolation(rule, layer, message)


class NamingRule:
    """Layer names follow ``<theme>_<subject>_<geom>`` in lowercase snake case."""

    rule = StandardRule.NAME_PATTERN

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag names that do not match the pattern."""
        return [
            _v(self.rule, info.name, "name does not match <theme>_<subject>_<geom> (lowercase)")
            for info in ctx.layers
            if parse_layer_name(info.name) is None
        ]


class ThemeRule:
    """The theme prefix is one of the documented themes."""

    rule = StandardRule.THEME

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag unknown themes."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            parsed = parse_layer_name(info.name)
            if parsed is not None and parsed.theme not in ctx.standards.themes:
                out.append(_v(self.rule, info.name, f"unknown theme '{parsed.theme}'"))
        return out


class GeometrySuffixRule:
    """The geometry suffix (pt, ln, pl, tbl, 3d) matches the stored geometry."""

    rule = StandardRule.GEOMETRY

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag a suffix that disagrees with the geometry type or Z dimension."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            parsed = parse_layer_name(info.name)
            if parsed is None:
                continue
            family, wants_z = expected_geometry(parsed)
            if family is None:
                if info.geometry_type is not None:
                    out.append(_v(self.rule, info.name, "suffix 'tbl' but the layer has geometry"))
                continue
            if info.geometry_type is None:
                out.append(_v(self.rule, info.name, f"suffix implies {family} but no geometry"))
                continue
            actual, has_z = base_geometry(info.geometry_type)
            if actual != family or has_z != wants_z:
                out.append(
                    _v(
                        self.rule,
                        info.name,
                        f"suffix implies {family}{' Z' if wants_z else ''}, "
                        f"layer holds {info.geometry_type}",
                    )
                )
        return out


class FieldNameRule:
    """Attribute names are lowercase snake case."""

    rule = StandardRule.FIELD_NAME

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag field names that are not lowercase snake case."""
        return [
            _v(self.rule, info.name, f"field '{f}' is not lowercase snake case")
            for info in ctx.layers
            for f in info.fields
            if FIELD_NAME_PATTERN.match(f) is None
        ]


class RequiredFieldsRule:
    """Layers described by the standard carry their required fields."""

    rule = StandardRule.REQUIRED_FIELD

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag missing required fields."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            have = set(info.fields)
            out.extend(
                _v(self.rule, info.name, f"required field '{spec.field}' is missing")
                for spec in ctx.standards.required_fields(info.name)
                if spec.field not in have
            )
        return out


class CodeValueRule:
    """Fields bound to a code list contain only codes of that list."""

    rule = StandardRule.CODE_VALUE

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag values that are not in the code list."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            for spec in ctx.standards.required_fields(info.name):
                if spec.code_list is None or spec.field not in info.fields:
                    continue
                bad = sorted(
                    ctx.distinct_values(info.name, spec.field) - ctx.standards.codes(spec.code_list)
                )
                if bad:
                    out.append(
                        _v(
                            self.rule,
                            info.name,
                            f"field '{spec.field}' has values outside list "
                            f"'{spec.code_list}': {bad[:5]}",
                        )
                    )
        return out


class PrimaryKeyRule:
    """Keys that the PostGIS schema declares as primary keys are unique (``sql/postgis``).

    A GeoPackage (SQLite) stores duplicate keys silently; PostGIS rejects them, so the same check
    runs here before a load. ``layer_keys.csv`` is tied to the DDL by a test.
    """

    rule = StandardRule.PRIMARY_KEY

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag layers whose key fields are missing or hold a duplicated key."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            key = ctx.standards.keys.get(info.name)
            if key is None:
                continue
            absent = [f for f in key if f not in info.fields]
            if absent:
                out.append(_v(self.rule, info.name, f"key field(s) {absent} are missing"))
                continue
            duplicated = duplicate_keys(ctx.key_values(info.name, key))
            if duplicated:
                shown = [v[0] if len(v) == 1 else v for v in duplicated[:5]]
                out.append(
                    _v(
                        self.rule,
                        info.name,
                        f"{len(duplicated)} duplicate key(s) on ({', '.join(key)}): {shown}",
                    )
                )
        return out


class CrsRule:
    """Spatial layers declare an EPSG code that their theme allows."""

    def __init__(self) -> None:
        """This rule reports two rule ids; ``rule`` names the primary one."""
        self.rule = StandardRule.CRS_DECLARED

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag undeclared and disallowed CRS codes."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            if info.geometry_type is None:
                continue
            if info.epsg is None:
                out.append(_v(StandardRule.CRS_DECLARED, info.name, "no EPSG code declared"))
                continue
            parsed = parse_layer_name(info.name)
            theme = ctx.standards.themes.get(parsed.theme) if parsed else None
            if theme is not None and info.epsg not in theme.allowed_epsg:
                out.append(
                    _v(
                        StandardRule.CRS_ALLOWED,
                        info.name,
                        f"EPSG:{info.epsg} not allowed for theme '{theme.theme}' "
                        f"(allowed: {', '.join(map(str, theme.allowed_epsg))})",
                    )
                )
        return out


class MetadataRule:
    """Every layer has a ``meta_layer`` row: title, source, CRS, date, synthetic flag, license."""

    rule = StandardRule.METADATA

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag missing, empty, inconsistent or malformed metadata."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            row = ctx.metadata.get(info.name)
            if row is None:
                out.append(_v(self.rule, info.name, "no row in meta_layer"))
                continue
            for key in METADATA_FIELDS:
                value = row.get(key)
                if key != "crs_epsg" and (value is None or str(value).strip() == ""):
                    out.append(_v(self.rule, info.name, f"metadata '{key}' is empty"))
            created = str(row.get("created") or "")
            if created and not ISO_DATE.match(created):
                out.append(
                    _v(self.rule, info.name, f"metadata 'created' is not an ISO date: {created}")
                )
            if str(row.get("synthetic")) not in ("0", "1", "True", "False", "true", "false"):
                out.append(
                    _v(self.rule, info.name, "metadata 'synthetic' flag (0 or 1) is missing")
                )
            declared = row.get("crs_epsg")
            declared_num = float(str(declared)) if declared not in (None, "") else float("nan")
            declared_int = None if math.isnan(declared_num) else int(declared_num)
            if declared_int != info.epsg:
                out.append(
                    _v(
                        self.rule,
                        info.name,
                        f"metadata CRS {declared_int} differs from layer CRS {info.epsg}",
                    )
                )
        return out


class VerticalDatumRule:
    """Layers with a Z coordinate name their vertical datum in ``meta_layer.vertical_datum``.

    A Z value without a datum is ambiguous by tens of metres here: ellipsoidal height and
    EGM2008 height differ by the geoid undulation (about 48 m at the site).
    """

    rule = StandardRule.VERTICAL_DATUM

    def check(self, ctx: CheckContext) -> list[StandardViolation]:
        """Flag 3D layers whose metadata carries no vertical datum (EPSG code of the height CRS)."""
        out: list[StandardViolation] = []
        for info in ctx.layers:
            if info.geometry_type is None or not base_geometry(info.geometry_type)[1]:
                continue
            value = str((ctx.metadata.get(info.name) or {}).get("vertical_datum") or "").strip()
            if "EPSG:" not in value:
                out.append(
                    _v(
                        self.rule,
                        info.name,
                        "3D layer without a vertical datum (meta_layer.vertical_datum "
                        "must name the height CRS by EPSG code)",
                    )
                )
        return out


DEFAULT_RULES: tuple[StandardRuleCheck, ...] = (
    NamingRule(),
    ThemeRule(),
    GeometrySuffixRule(),
    FieldNameRule(),
    RequiredFieldsRule(),
    CodeValueRule(),
    PrimaryKeyRule(),
    CrsRule(),
    MetadataRule(),
    VerticalDatumRule(),
)


@dataclass(frozen=True)
class StandardsReport:
    """Result of a standards check."""

    path: str
    n_layers: int
    violations: tuple[StandardViolation, ...]

    @property
    def passed(self) -> bool:
        """True when no rule is broken."""
        return not self.violations

    def counts_by_rule(self) -> dict[str, int]:
        """Violations per rule id."""
        counts: dict[str, int] = {}
        for v in self.violations:
            counts[v.rule.value] = counts.get(v.rule.value, 0) + 1
        return counts

    def to_markdown(self) -> str:
        """Human-readable report."""
        head = [
            "# Data standards check",
            "",
            f"- File: `{self.path}`",
            f"- Layers checked: {self.n_layers}",
            f"- Result: {'PASS' if self.passed else 'FAIL'} ({len(self.violations)} violations)",
            "",
        ]
        if self.violations:
            head += ["| rule | layer | message |", "|---|---|---|"]
            head += [f"| {v.rule.value} | {v.layer} | {v.message} |" for v in self.violations]
        return "\n".join(head) + "\n"


class CheckStandards:
    """Run every rule against the layers of a GeoPackage."""

    def __init__(
        self,
        inspector: GeoPackageInspector,
        standards: Standards,
        rules: tuple[StandardRuleCheck, ...] = DEFAULT_RULES,
    ) -> None:
        """Wire the inspector, the loaded standards and the rule set."""
        self._inspector = inspector
        self._standards = standards
        self._rules = rules

    def execute(self, path: Path) -> StandardsReport:
        """Check ``path``; ``meta_layer`` and other reserved tables are exempt from naming."""
        layers = tuple(
            info for info in self._inspector.layers(path) if info.name not in RESERVED_TABLES
        )
        ctx = CheckContext(
            standards=self._standards,
            layers=layers,
            metadata=self._inspector.metadata(path),
            distinct_values=lambda layer, field: self._inspector.distinct_values(
                path, layer, field
            ),
            key_values=lambda layer, fields: self._inspector.key_values(path, layer, fields),
        )
        violations = tuple(v for rule in self._rules for v in rule.check(ctx))
        return StandardsReport(str(path), len(layers), violations)
