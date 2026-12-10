"""Geodesy report use case with fake ports: the arithmetic and what the markdown states."""

import math
from dataclasses import dataclass
from pathlib import Path

import pytest

from porphyry_geomodel.application.geodesy_ports import (
    CrsIdentity,
    GeoidValue,
    GridFactors,
    HorizontalDatumInfo,
    LegacyCase,
    Wgs84Difference,
)
from porphyry_geomodel.application.geodesy_report import (
    DeclinationInput,
    GeodesyParams,
    ReportGeodesy,
)
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Collar
from porphyry_geomodel.domain.helmert import ControlPoint, fit_helmert_2d
from porphyry_geomodel.domain.plate_motion import EulerPole, displacement_m, site_velocity
from tests.unit.application.test_crs_report import FakeConverter, MemorySink


@dataclass
class Repo:
    collars: tuple[Collar, ...]

    def load(self) -> DrillholeDatabase:
        return DrillholeDatabase(self.collars, (), (), ())


class Grid:
    def factors(self, lon: float, lat: float) -> GridFactors:
        return GridFactors(scale=1.00025, convergence_deg=0.0718, radius_m=6_356_800.0)


class Geoid:
    def undulation(self, lon: float, lat: float) -> GeoidValue:
        return GeoidValue("EGM2008 height", 3855, 47.5, 0.113, "fake grid")


class Catalogue:
    def horizontal_datum(self) -> HorizontalDatumInfo:
        ident = CrsIdentity(9470, "SRGI2013")
        return HorizontalDatumInfo(
            ident, CrsIdentity(9469, "SRGI2013"), CrsIdentity(9468, "SRGI2013"),
            CrsIdentity(9490, "SRGI2013 / UTM zone 50S"), None, 2012.0,
        )  # fmt: skip

    def wgs84_difference(self, lon: float, lat: float) -> Wgs84Difference:
        return Wgs84Difference("fake op", 1.2, 0.18, 0.02)

    def legacy_cases(self, lon: float, lat: float) -> list[LegacyCase]:
        return [
            LegacyCase(
                "id74", "role", CrsIdentity(4238, "ID74"), CrsIdentity(23890, "ID74 / UTM zone 50S"),
                "op", "EPSG:1", 3.2, "Indonesia - onshore.", True, 29.0, 1.00025, "",
            )
        ]  # fmt: skip


SUNDA = EulerPole(0.047, -1.000, 0.975)


def _points() -> list[ControlPoint]:
    t = MineGridTransform(10000.0, 20000.0, 270000.0, 9780000.0, 27.0, scale=1.00018)
    pts = []
    for i, (x, y) in enumerate([(9200.0, 19300.0), (10800.0, 19250.0), (10900.0, 20800.0)]):
        e, n = t.to_utm(x, y)
        pts.append(ControlPoint(f"C{i}", x, y, float(e), float(n)))
    return pts


def _run(sink: MemorySink) -> "object":
    fit = fit_helmert_2d(_points())
    t = fit.to_transform(10000.0, 20000.0, 1000.0)
    collars = tuple(Collar(f"H{i}", 10000.0, 20000.0, 1444.0, 100.0) for i in range(3))
    return ReportGeodesy(
        Repo(collars),
        fit,
        t,
        FakeConverter(),  # type: ignore[arg-type]
        Grid(),
        Geoid(),
        Catalogue(),
        DeclinationInput(
            0.286, 0.293, -0.0105, "2026-12-10", "WMM-2025", "calculator", True,
            -18.999, 42080.0, "BGS web service",
        ),
        GeodesyParams(
            2026.94, SUNDA, "ITRF2008-PMM", "plate source", "datum definition",
            1000.0, "INAGeoid2020 v2", "verify", 315.0,
        ),
        sink,
    ).execute()  # fmt: skip


def test_heights_scale_and_azimuths_are_derived_from_the_ports() -> None:
    sink = MemorySink()
    r = _run(sink)
    assert r.elevation_m == pytest.approx(444.0)  # type: ignore[attr-defined]
    assert r.ellipsoidal_height_m == pytest.approx(491.5)  # type: ignore[attr-defined]
    assert r.combined_factor == pytest.approx(  # type: ignore[attr-defined]
        1.00025 * 6_356_800.0 / (6_356_800.0 + 491.5)
    )
    assert r.chain.convergence_deg == pytest.approx(0.0718)  # type: ignore[attr-defined]
    assert r.chain.mine_rotation_deg == pytest.approx(27.0)  # type: ignore[attr-defined]
    # FakeConverter places the reference point at lon 27, lat 9.78 (E / 1e4, N / 1e6)
    v = site_velocity(SUNDA, 27.0, 9.78, 491.5)
    de, dn = displacement_m(v, 2012.0, 2026.94)
    assert r.epoch_drift_m == pytest.approx(math.hypot(de, dn))  # type: ignore[attr-defined]
    assert r.tm_check.rows == ()  # type: ignore[attr-defined]
    assert r.fit.rms_m < 1e-6  # type: ignore[attr-defined]


def test_the_report_states_datum_vertical_scale_fit_and_azimuth_numbers() -> None:
    sink = MemorySink()
    _run(sink)
    text = sink.files["geodesy_report.md"]
    for needle in (
        "SRGI2013",
        "9470",
        "h = H + N",
        "N = +47.500 m",
        "ground-scaled",
        "Residual RMS",
        "Declination +0.286 deg east",
        "-18.999",
        "42080 nT",
        "ITRF2008-PMM",
        "WMM-2025",
        "read from the official calculator",
        "gyro",
        "FICTIONAL",
        "ID74",
    ):
        assert needle in text, needle
    assert Path("geodesy_report.md") in [Path(k) for k in sink.files]


def test_text_taken_from_the_epsg_database_does_not_double_its_full_stop() -> None:
    sink = MemorySink()
    _run(sink)
    assert "onshore.." not in sink.files["geodesy_report.md"]
