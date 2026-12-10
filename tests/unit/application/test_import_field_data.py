"""UC-7: the import validates, reprojects, appends and reports (all ports faked)."""

from datetime import date
from pathlib import Path

from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.gis_ports import Array
from porphyry_geomodel.application.import_field_data import (
    REJECTED_NAME,
    REPORT_NAME,
    ImportFieldData,
)
from porphyry_geomodel.domain.field_data import FieldRecord
from porphyry_geomodel.domain.standards import CodeEntry, Standards

TODAY = date(2026, 6, 1)


class FakeConverter:
    """Shifts WGS 84 degrees to UTM metres linearly (enough to test the wiring)."""

    utm_epsg = 32750

    def wgs84_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        return (lon - 119.0) * 100_000.0, (lat + 5.0) * 100_000.0


class FakeSource:
    def __init__(self, records: list[FieldRecord]) -> None:
        self._records = records

    def read(self, path: Path) -> list[FieldRecord]:
        return self._records


class FakeStore:
    def __init__(self, existing: dict[str, LayerData] | None = None) -> None:
        self.layers = existing or {}

    def existing(self, layer: str) -> LayerData | None:
        return self.layers.get(layer)


class FakePublisher:
    def __init__(self) -> None:
        self.published: dict[str, LayerData] = {}

    def publish(self, layers: list[LayerData]) -> None:  # type: ignore[override]
        for layer in layers:
            self.published[layer.name] = layer


class FakeSink:
    def __init__(self) -> None:
        self.files: dict[str, str] = {}

    def write(self, name: str, text: str) -> Path:
        self.files[name] = text
        return Path(name)


def _standards() -> Standards:
    lists = {
        "lithology": (CodeEntry("POR", ""),),
        "alteration": (CodeEntry("POT", ""),),
        "weathering": (CodeEntry("OXD", ""),),
        "sample_type": (CodeEntry("SOIL", ""), CodeEntry("ROCK_CHIP", "")),
    }
    return Standards(themes={}, lists=lists)


def _soil(
    row: int, sid: str, lon: float = 119.5, lat: float = -4.9, **extra: object
) -> FieldRecord:
    attrs: dict[str, object] = {
        "sample_id": sid,
        "sample_type": "SOIL",
        "observed_on": "2026-03-14",
        "depth_cm": 25,
    }
    attrs.update(extra)
    return FieldRecord("field_soil_pt", row, attrs, lon, lat)


def _use_case(
    records: list[FieldRecord], store: FakeStore | None = None, max_distance: float = 100_000.0
) -> tuple[ImportFieldData, FakePublisher, FakeSink]:
    publisher, sink = FakePublisher(), FakeSink()
    use_case = ImportFieldData(
        FakeSource(records),
        store or FakeStore(),
        publisher,
        FakeConverter(),  # type: ignore[arg-type]
        _standards(),
        sink,
        (50_000.0, 10_000.0),
        max_distance,
    )
    return use_case, publisher, sink


def test_valid_records_are_reprojected_and_published() -> None:
    use_case, publisher, _ = _use_case([_soil(0, "S1"), _soil(1, "S2", lon=119.6)])
    result = use_case.execute(Path("in.gpkg"), TODAY, synthetic=True, origin="unit test")
    assert result.accepted["field_soil_pt"] == 2
    assert result.n_accepted == 2
    assert not result.rejected
    layer = publisher.published["field_soil_pt"]
    assert layer.epsg == 32750
    assert layer.synthetic is True
    assert layer.columns["sample_id"] == ["S1", "S2"]
    assert layer.geometries is not None
    assert layer.geometries[0].startswith("POINT (50000.0000 10000.0000)")
    assert layer.columns["depth_cm"] == [25.0, 25.0]


def test_invalid_records_are_reported_and_never_loaded() -> None:
    records = [
        _soil(0, "S1"),
        _soil(1, "S2", depth_cm=-1),
        _soil(2, "S1"),  # duplicate of the first
        _soil(3, "S4", lon=125.0),  # far outside the project area
    ]
    use_case, publisher, sink = _use_case(records, max_distance=20_000.0)
    result = use_case.execute(Path("in.gpkg"), TODAY, synthetic=True, origin="unit test")
    assert result.accepted["field_soil_pt"] == 1
    assert [r.row for r in result.rejected] == [1, 2, 3]
    assert "below 0" in result.rejected[0].reasons[0]
    assert "already loaded or repeated" in result.rejected[1].reasons[0]
    assert "km from the project" in result.rejected[2].reasons[0]
    assert publisher.published["field_soil_pt"].columns["sample_id"] == ["S1"]
    assert "| field_soil_pt | 4 | 1 | 3 |" in sink.files[REPORT_NAME]
    assert "S4" in sink.files[REJECTED_NAME]


def test_loaded_records_are_appended_and_a_second_import_is_idempotent() -> None:
    first, publisher, _ = _use_case([_soil(0, "S1")])
    first.execute(Path("in.gpkg"), TODAY, synthetic=True, origin="unit test")
    store = FakeStore(dict(publisher.published))
    second, publisher2, _ = _use_case([_soil(0, "S1"), _soil(1, "S9", lon=119.55)], store)
    result = second.execute(Path("in.gpkg"), TODAY, synthetic=False, origin="other")
    assert result.accepted["field_soil_pt"] == 1
    assert len(result.rejected) == 1
    merged = publisher2.published["field_soil_pt"]
    assert merged.columns["sample_id"] == ["S1", "S9"]
    assert merged.source == "unit test"  # an existing layer keeps its provenance
    assert merged.synthetic is False  # synthetic and real records mixed: not a synthetic layer
    assert merged.n_features == 2


def test_nothing_is_published_when_every_record_is_invalid() -> None:
    use_case, publisher, sink = _use_case([_soil(0, "")])
    result = use_case.execute(Path("in.gpkg"), TODAY, synthetic=True, origin="unit test")
    assert result.n_accepted == 0
    assert publisher.published == {}
    assert "Loaded 0 record(s), rejected 1." in sink.files[REPORT_NAME]
