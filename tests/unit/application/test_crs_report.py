"""CRS report use case with a fake converter (no projection library)."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.crs_report import CrsReport, LegacyCollar, ReportCrsChain
from porphyry_geomodel.application.gis_ports import LegacyOperation
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar

Array = NDArray[np.float64]


class FakeConverter:
    """Shifts legacy coordinates by a constant to emulate a datum shift."""

    utm_epsg = 9490

    def utm_to_geographic(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        return easting / 1e4, northing / 1e6

    def geographic_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        return lon * 1e4, lat * 1e6

    def utm_to_wgs84(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        return easting / 1e4, northing / 1e6

    def wgs84_to_utm(self, lon: Array, lat: Array) -> tuple[Array, Array]:
        return lon * 1e4, lat * 1e6

    def legacy_operation(self) -> LegacyOperation:
        return LegacyOperation("fake op", "TEST:1", 3.0, "legacy", "WGS 84")

    def legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        return easting + 30.0, northing - 40.0

    def utm_to_legacy(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        return easting - 30.0, northing + 40.0

    def naive_legacy_to_utm(self, easting: Array, northing: Array) -> tuple[Array, Array]:
        return easting, northing


@dataclass
class FakeRepo:
    collars: tuple[Collar, ...]

    def load(self) -> DrillholeDatabase:
        return DrillholeDatabase(self.collars, (), (), ())


class MemorySink:
    def __init__(self) -> None:
        self.files: dict[str, str] = {}

    def write(self, name: str, text: str) -> Path:
        self.files[name] = text
        return Path(name)


def test_report_has_exact_round_trip_and_shift() -> None:
    collars = tuple(
        Collar(f"BH{i:03d}", 9900.0 + 37.0 * i, 19950.0 + 11.0 * i, 1450.0, 300.0)
        for i in range(10)
    )
    sink = MemorySink()
    transform = MineGridTransform(10000, 20000, 790000, 9540000, 27.0)
    report = ReportCrsChain(FakeRepo(collars), transform, FakeConverter(), sink, 4).execute()
    assert report.roundtrip_max_error_m < 1e-6
    assert len(report.legacy_collars) == 4
    assert all(abs(c.residual_m) < 1e-9 for c in report.legacy_collars)
    assert report.datum_shift_range_m == (50.0, 50.0)
    text = sink.files["crs_report.md"]
    assert "fake op" in text
    assert "FICTIONAL" in text
    assert "3 m" in text


def _report(shifts: list[float]) -> CrsReport:
    legacy = tuple(
        LegacyCollar(f"H{i}", 0.0, 0.0, 0.0, 0.0, 114.9, -2.0, s, 0.0) for i, s in enumerate(shifts)
    )
    op = LegacyOperation("fake op", "TEST:1", 3.0, "legacy", "WGS 84")
    return CrsReport(9490, 114.9, -2.0, 27.0, 10, 1e-9, op, legacy)


def test_an_equal_shift_range_prints_one_value_not_a_degenerate_range() -> None:
    text = _report([30.0412, 30.0438]).to_markdown()
    assert "30.0-30.0" not in text
    assert "30.04 m at every legacy collar" in text


def test_a_real_shift_range_prints_both_ends() -> None:
    assert _report([29.91, 30.12]).datum_shift_text == "29.91-30.12 m"


def test_the_round_trip_is_described_as_a_consistency_check() -> None:
    text = _report([30.0]).to_markdown()
    assert "consistency check" in text
    assert "not an accuracy check" in text


def test_the_legacy_shift_is_named_as_a_grid_shift_not_the_datum_shift_alone() -> None:
    """The collar table compares legacy *grid* numbers with SRGI2013 grid numbers.

    That shift holds the datum shift plus the grid difference from the legacy ellipsoid (ID74 /
    UTM 50S is projected on the Indonesian National Spheroid, not on WGS 84), so it differs from
    the datum-only shift of the geodesy report (29.96 m against 29.04 m at the site). The report
    must say which one it is and not call it a WGS 84 reading.
    """
    text = _report([29.96]).to_markdown()
    assert "as WGS 84 (no datum shift)" not in text
    assert "grid numbers" in text
    assert "ellipsoid" in text
    assert "geodesy_report.md" in text.split("## Legacy datum", 1)[1]
