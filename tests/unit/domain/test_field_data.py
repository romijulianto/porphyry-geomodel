"""UC-7 domain rules: field template specification and record validation."""

from datetime import date

import pytest

from porphyry_geomodel.domain.field_data import (
    FIELD_LAYERS,
    FieldRecord,
    Kind,
    layer_spec,
    parse_iso_date,
    validate_record,
)
from porphyry_geomodel.domain.standards import CodeEntry, Standards

TODAY = date(2026, 6, 1)


def _standards() -> Standards:
    lists = {
        "lithology": (CodeEntry("AND", ""), CodeEntry("POR", "")),
        "alteration": (CodeEntry("POT", ""), CodeEntry("PHY", "")),
        "weathering": (CodeEntry("OXD", ""), CodeEntry("LCH", "")),
        "sample_type": (CodeEntry("SOIL", ""), CodeEntry("ROCK_CHIP", "")),
    }
    return Standards(themes={}, lists=lists, fields=())


def _soil(**changes: object) -> FieldRecord:
    attrs: dict[str, object] = {
        "sample_id": "S-001",
        "sample_type": "SOIL",
        "observed_on": "2026-03-14",
        "depth_cm": 30,
    }
    attrs.update(changes)
    return FieldRecord("field_soil_pt", 0, attrs, 119.61, -4.16)


def test_a_complete_record_is_valid() -> None:
    assert validate_record(_soil(), _standards(), TODAY) == []


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"sample_id": " "}, "required field 'sample_id'"),
        ({"sample_id": None}, "required field 'sample_id'"),
        ({"sample_type": "ROCK_CHIP"}, "not in code list"),  # wrong type for the soil layer
        ({"sample_type": "XXX"}, "not in code list"),
        ({"observed_on": "14/03/2026"}, "not an ISO date"),
        ({"observed_on": "2026-02-30"}, "not an ISO date"),
        ({"observed_on": "2099-01-01"}, "in the future"),
        ({"depth_cm": -5}, "below 0"),
        ({"depth_cm": 400}, "above 200"),
        ({"depth_cm": "deep"}, "not a number"),
        ({"depth_cm": float("nan")}, "required field 'depth_cm'"),
    ],
)
def test_each_rule_rejects_its_violation(changes: dict[str, object], fragment: str) -> None:
    reasons = validate_record(_soil(**changes), _standards(), TODAY)
    assert any(fragment in r for r in reasons), reasons


@pytest.mark.parametrize(
    ("lon", "lat", "fragment"),
    [
        (None, -4.0, "no position"),
        (119.0, float("nan"), "no position"),
        (190.0, 0.5, "outside the WGS 84 range"),
        (0.0, 0.0, "no GPS fix"),
    ],
)
def test_unusable_positions_are_rejected(
    lon: float | None, lat: float | None, fragment: str
) -> None:
    record = FieldRecord("field_soil_pt", 3, _soil().attributes, lon, lat)
    assert any(fragment in r for r in validate_record(record, _standards(), TODAY))


def test_outcrop_needs_lithology_alteration_and_weathering_codes() -> None:
    attrs = {
        "obs_id": "O-1",
        "observed_on": "2026-03-01",
        "lith_code": "POR",
        "alteration": "ZZZ",
        "weathering": "OXD",
        "dip_deg": 120,
    }
    reasons = validate_record(
        FieldRecord("field_outcrop_pt", 0, attrs, 119.6, -4.1), _standards(), TODAY
    )
    assert len(reasons) == 2
    assert any("alteration 'ZZZ'" in r for r in reasons)
    assert any("above 90" in r for r in reasons)


def test_integer_columns_reject_fractions() -> None:
    attrs = {
        "obs_id": "O-1",
        "observed_on": "2026-03-01",
        "lith_code": "POR",
        "alteration": "POT",
        "weathering": "OXD",
        "strike_deg": 10.5,
    }
    reasons = validate_record(
        FieldRecord("field_outcrop_pt", 0, attrs, 119.6, -4.1), _standards(), TODAY
    )
    assert any("whole number" in r for r in reasons)


def test_parse_iso_date() -> None:
    assert parse_iso_date("2026-03-14") == date(2026, 3, 14)
    assert parse_iso_date("2026-3-14") is None


def test_unknown_layer_is_a_key_error() -> None:
    with pytest.raises(KeyError):
        layer_spec("field_unknown_pt")


def test_layer_specs_follow_the_naming_standard_and_the_packaged_required_fields() -> None:
    from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository

    standards = CodeListRepository().load()
    for spec in FIELD_LAYERS:
        assert spec.name.startswith("field_")
        assert spec.name.endswith("_pt")
        required = {c.name: c.code_list for c in spec.columns if c.required}
        for std in standards.required_fields(spec.name):
            assert std.field in required, (spec.name, std.field)
            assert required[std.field] == std.code_list
        assert spec.column(spec.id_field).required
        for col in spec.columns:
            if col.code_list:
                assert standards.codes(col.code_list)
            assert col.kind in Kind
    # a layer-specific type restriction must itself be a valid code
    assert "ROCK_CHIP" in standards.codes("sample_type")
