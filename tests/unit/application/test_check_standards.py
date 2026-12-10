"""One test per standards rule, with a fake inspector (no GeoPackage needed)."""

from pathlib import Path

from porphyry_geomodel.application.check_standards import CheckStandards, StandardsReport
from porphyry_geomodel.application.gis_ports import LayerInfo
from porphyry_geomodel.domain.standards import (
    CodeEntry,
    FieldSpec,
    StandardRule,
    Standards,
    Theme,
)

STANDARDS = Standards(
    themes={
        "dh": Theme("dh", "drillholes", (32750,)),
        "ref": Theme("ref", "reference", (4326,)),
    },
    lists={"lithology": (CodeEntry("AND", "andesite"), CodeEntry("POR", "porphyry"))},
    fields=(
        FieldSpec("dh_lithology_tbl", "hole_id"),
        FieldSpec("dh_lithology_tbl", "lith_code", "lithology"),
    ),
    keys={
        "dh_lithology_tbl": ("hole_id", "from_m"),
        "dh_collar_pt3d": ("hole_id",),
        "dh_legacycollar_pt": ("hole_id",),
    },
)
GOOD_META = {
    "title": "t",
    "source": "s",
    "crs_epsg": 32750,
    "created": "2026-12-10",
    "synthetic": 1,
    "license": "CC BY 4.0",
}


class FakeInspector:
    def __init__(
        self,
        layers: list[LayerInfo],
        meta: dict[str, dict[str, object]] | None = None,
        values: dict[tuple[str, str], set[str]] | None = None,
        keys: dict[str, list[tuple[object, ...]]] | None = None,
    ) -> None:
        self._layers, self._values = layers, values or {}
        self._keys = keys or {}
        self._meta = meta if meta is not None else {}

    def layers(self, path: Path) -> list[LayerInfo]:
        return self._layers

    def metadata(self, path: Path) -> dict[str, dict[str, object]]:
        return self._meta

    def distinct_values(self, path: Path, layer: str, field: str) -> set[str]:
        return self._values.get((layer, field), set())

    def key_values(
        self, path: Path, layer: str, fields: tuple[str, ...]
    ) -> list[tuple[object, ...]]:
        return self._keys.get(layer, [])


def run(layer: LayerInfo, meta: dict[str, object] | None = None, **kw: set[str]) -> StandardsReport:
    values = {(layer.name, k): v for k, v in kw.items()}
    metadata = {layer.name: {**GOOD_META, **(meta or {})}}
    return CheckStandards(FakeInspector([layer], metadata, values), STANDARDS).execute(
        Path("x.gpkg")
    )


def rules(report: StandardsReport) -> set[StandardRule]:
    return {v.rule for v in report.violations}


GOOD = LayerInfo("dh_legacycollar_pt", "Point", 32750, ("hole_id",))
LITH = LayerInfo("dh_lithology_tbl", None, None, ("hole_id", "from_m", "lith_code"))


def test_a_conforming_layer_passes() -> None:
    assert run(GOOD).passed
    assert run(LITH, {"crs_epsg": None}, lith_code={"AND"}).passed


def test_meta_layer_is_exempt_from_naming() -> None:
    meta = LayerInfo("meta_layer", None, None, ("layer_name",))
    assert CheckStandards(FakeInspector([meta]), STANDARDS).execute(Path("x")).passed


def test_rule_name_pattern() -> None:
    assert StandardRule.NAME_PATTERN in rules(run(LayerInfo("SoilSamples", "Point", 32750, ())))


def test_rule_theme() -> None:
    assert rules(run(LayerInfo("foo_soil_pt", "Point", 32750, ()))) >= {StandardRule.THEME}


def test_rule_geometry_suffix_family_and_z_and_table() -> None:
    assert StandardRule.GEOMETRY in rules(run(LayerInfo("dh_trace_ln", "Point", 32750, ())))
    assert StandardRule.GEOMETRY in rules(run(LayerInfo("dh_trace_ln3d", "LineString", 32750, ())))
    assert StandardRule.GEOMETRY in rules(run(LayerInfo("dh_assay_tbl", "Point", 32750, ())))
    assert StandardRule.GEOMETRY in rules(run(LayerInfo("dh_x_pt", None, None, ())))


def test_rule_vertical_datum_is_required_for_z_layers_only() -> None:
    z_layer = LayerInfo("dh_trace_ln3d", "LineString Z", 32750, ())
    assert StandardRule.VERTICAL_DATUM in rules(run(z_layer))
    assert StandardRule.VERTICAL_DATUM in rules(run(z_layer, {"vertical_datum": "  "}))
    assert StandardRule.VERTICAL_DATUM in rules(run(z_layer, {"vertical_datum": "metres"}))
    assert StandardRule.VERTICAL_DATUM not in rules(
        run(z_layer, {"vertical_datum": "EGM2008 height (EPSG:3855)"})
    )
    flat = LayerInfo("dh_legacycollar_pt", "Point", 32750, ())
    assert StandardRule.VERTICAL_DATUM not in rules(run(flat))


def test_rule_field_name() -> None:
    bad = LayerInfo("dh_legacycollar_pt", "Point", 32750, ("hole_id", "HoleType"))
    assert StandardRule.FIELD_NAME in rules(run(bad))


def test_rule_required_field() -> None:
    bad = LayerInfo("dh_lithology_tbl", None, None, ("hole_id",))
    report = run(bad, {"crs_epsg": None})
    assert StandardRule.REQUIRED_FIELD in rules(report)
    assert "lith_code" in report.violations[0].message


def test_rule_code_value() -> None:
    report = run(LITH, {"crs_epsg": None}, lith_code={"AND", "XXX"})
    assert rules(report) == {StandardRule.CODE_VALUE}
    assert "XXX" in report.violations[0].message


def _keyed(layer: LayerInfo, keys: list[tuple[object, ...]]) -> StandardsReport:
    meta = {layer.name: {**GOOD_META, "crs_epsg": layer.epsg}}
    inspector = FakeInspector([layer], meta, keys={layer.name: keys})
    return CheckStandards(inspector, STANDARDS).execute(Path("x.gpkg"))


def test_rule_primary_key_flags_duplicates_and_missing_key_fields() -> None:
    lith = LayerInfo("dh_lithology_tbl", None, None, ("hole_id", "from_m", "lith_code"))
    assert _keyed(lith, [("BH1", 0.0), ("BH1", 2.0), ("BH2", 0.0)]).passed
    report = _keyed(lith, [("BH1", 0.0), ("BH1", 0.0), ("BH2", 0.0)])
    assert rules(report) == {StandardRule.PRIMARY_KEY}
    assert "('BH1', 0.0)" in report.violations[0].message
    no_key = LayerInfo("dh_lithology_tbl", None, None, ("hole_id", "lith_code"))
    assert any("missing" in v.message for v in _keyed(no_key, []).violations)
    assert _keyed(GOOD, [("BH1",), ("BH1",)]).counts_by_rule() == {"STD-PK": 1}


def test_rule_crs_declared() -> None:
    bad = LayerInfo("dh_legacycollar_pt", "Point", None, ("hole_id",))
    assert StandardRule.CRS_DECLARED in rules(run(bad, {"crs_epsg": None}))


def test_rule_crs_allowed_per_theme() -> None:
    assert StandardRule.CRS_ALLOWED in rules(
        run(LayerInfo("dh_legacycollar_pt", "Point", 4326, ()), {"crs_epsg": 4326})
    )
    assert run(LayerInfo("ref_deposit_pt", "Point", 4326, ()), {"crs_epsg": 4326}).passed


def test_rule_metadata_missing_row_empty_field_flags_and_crs_mismatch() -> None:
    no_row = CheckStandards(FakeInspector([GOOD], {}), STANDARDS).execute(Path("x"))
    assert rules(no_row) == {StandardRule.METADATA}
    assert StandardRule.METADATA in rules(run(GOOD, {"license": ""}))
    assert StandardRule.METADATA in rules(run(GOOD, {"created": "10/12/2026"}))
    assert StandardRule.METADATA in rules(run(GOOD, {"synthetic": None}))
    assert run(GOOD, {"synthetic": 0}).passed  # public data carry the flag 0
    mismatch = run(GOOD, {"crs_epsg": 4326})
    assert any("differs" in v.message for v in mismatch.violations)


def test_report_markdown_and_counts() -> None:
    report = run(LayerInfo("Bad", "Point", 32750, ()))
    text = report.to_markdown()
    assert "FAIL" in text
    assert "STD-NAME" in text
    assert report.counts_by_rule()["STD-NAME"] == 1
