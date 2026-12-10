"""Drillhole CSV sets (collar, survey, assay, lithology) in the header conventions of four packages.

All packages import a collar table, a downhole survey table and interval tables keyed by hole
id. They differ in column names, coordinate order and field-name length limits; each
``PackageProfile`` records those differences (documented in ``docs/interoperability.md``), so one
exporter class serves every package (DRY) and a new package is a new profile, not new code.

Dip is stored negative-downward in the source database and azimuth in degrees clockwise from
grid north. A profile writes the sign its package documents (``dip_positive_down``): the sign
and its source are checked against vendor help pages and recorded per profile (AC79, ADR-0025);
a convention that could not be confirmed from an official page says ``unverified`` and keeps the
source sign. Coordinates carry six decimals.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.drillhole import Assay, Collar, LithologyInterval, SurveyStation
from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.infrastructure.interop.common import bundle_of, fmt


@dataclass(frozen=True)
class PackageProfile:
    """Column names per table; ``northing_first`` swaps the x/y order of the collar table."""

    name: str
    collar: tuple[str, str, str, str, str]  # hole, x(east), y(north), z(rl), depth
    survey: tuple[str, str, str, str]  # hole, depth, azimuth, dip
    interval: tuple[str, str, str]  # hole, from, to
    lithology: tuple[str, str]  # lith code, weathering
    assay: tuple[str, str, str, str]  # sample id, cu, au, batch
    northing_first: bool = False
    #: True when the package expects positive dip for a hole pointing down.
    dip_positive_down: bool = False
    #: ``confirmed`` (vendor page in ``dip_source``, read on ``dip_read_on``) or ``unverified``.
    dip_status: str = "unverified"
    dip_source: str = ""
    dip_read_on: str = ""


LEAPFROG = PackageProfile(
    "leapfrog",
    ("Hole ID", "Easting", "Northing", "Elevation", "Max Depth"),
    ("Hole ID", "Depth", "Azimuth", "Dip"),
    ("Hole ID", "From", "To"),
    ("Lithology", "Weathering"),
    ("Sample ID", "Cu_pct", "Au_ppm", "Batch"),
    dip_status="confirmed",
    dip_source="https://help.seequent.com/Geo/5.1/en-GB/Content/drillholes/import-drillholes.htm",
    dip_read_on="2026-12-10",
)
MICROMINE = PackageProfile(
    "micromine",
    ("HOLEID", "EAST", "NORTH", "RL", "DEPTH"),
    ("HOLEID", "DEPTH", "AZIMUTH", "DIP"),
    ("HOLEID", "FROM", "TO"),
    ("LITH", "WEATH"),
    ("SAMPLE", "CU_PCT", "AU_PPM", "BATCH"),
    dip_status="confirmed",  # negative inclination = down holes (survey file help)
    dip_source="https://webhelp.micromine.com/mm/25.5/English/Content/mmdhole/IDH_DRILLHOLE_DATABASE_PROPERTIES3.htm",
    dip_read_on="2026-12-11",
)
DATAMINE = PackageProfile(
    "datamine",
    ("BHID", "XCOLLAR", "YCOLLAR", "ZCOLLAR", "DEPTH"),
    ("BHID", "AT", "BRG", "DIP"),
    ("BHID", "FROM", "TO"),
    ("LITH", "WEATH"),
    ("SAMPLE", "CU", "AU", "BATCH"),
    dip_positive_down=True,  # HOLES3D / DESURV: DIPMETH default 1, positive dip points downwards
    dip_status="confirmed",
    dip_source="https://docs.dataminesoftware.com/StudioUG/Latest/Process_Help_XML/holes3d.htm",
    dip_read_on="2026-12-11",
)
SURPAC = PackageProfile(
    "surpac",
    ("hole_id", "x", "y", "z", "max_depth"),
    ("hole_id", "depth", "angle1", "angle2"),
    ("hole_id", "depth_from", "depth_to"),
    ("lith", "weath"),
    ("sample_id", "cu_pct", "au_ppm", "batch"),
    northing_first=True,
)
PROFILES = {p.name: p for p in (LEAPFROG, MICROMINE, DATAMINE, SURPAC)}


def _write(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _dip(profile: PackageProfile, dip: float) -> float:
    """Dip as the package expects it (the source database is negative-downward)."""
    return -dip if profile.dip_positive_down else dip


def _num(v: float | None) -> str:
    return "" if v is None else fmt(v)


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class DrillholeCsvExporter:
    """``InteropExporter`` writing the four CSV tables of one package under ``<package>/``."""

    def __init__(self, profile: PackageProfile) -> None:
        """Choose the package conventions."""
        self.profile = profile
        self.format_name = f"csv-{profile.name}"

    def _dir(self, directory: Path) -> Path:
        return directory / self.profile.name

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        """Write ``collar.csv``, ``survey.csv``, ``assay.csv`` and ``lithology.csv``."""
        p, db = self.profile, bundle.database
        out = self._dir(directory)
        out.mkdir(parents=True, exist_ok=True)
        hole, x, y, z, depth = p.collar
        collar_header = [hole, y, x, z, depth] if p.northing_first else [hole, x, y, z, depth]
        collar_rows = [
            [
                c.hole_id,
                *(map(fmt, (c.y, c.x) if p.northing_first else (c.x, c.y))),
                fmt(c.z),
                fmt(c.max_depth),
            ]
            for c in db.collars
        ]
        _write(out / "collar.csv", collar_header, collar_rows)
        _write(
            out / "survey.csv",
            list(p.survey),
            [
                [s.hole_id, fmt(s.depth), fmt(s.azimuth), fmt(_dip(p, s.dip))]
                for s in db.surveys
            ],
        )
        h, f, t = p.interval
        _write(
            out / "assay.csv",
            [h, p.assay[0], f, t, p.assay[1], p.assay[2], p.assay[3]],
            [
                [
                    a.hole_id,
                    a.sample_id,
                    fmt(a.from_m),
                    fmt(a.to_m),
                    _num(a.cu_pct),
                    _num(a.au_ppm),
                    a.batch_id,
                ]
                for a in db.assays
            ],
        )
        _write(
            out / "lithology.csv",
            [h, f, t, *p.lithology],
            [
                [i.hole_id, fmt(i.from_m), fmt(i.to_m), i.lith_code, i.weathering]
                for i in db.lithologies
            ],
        )
        return [out / n for n in ("collar.csv", "survey.csv", "assay.csv", "lithology.csv")]

    def read_back(self, directory: Path) -> InteropBundle:
        """Read the four tables back through the same profile."""
        p = self.profile
        out = self._dir(directory)
        hole, x, y, z, depth = p.collar
        collars = tuple(
            Collar(r[hole], float(r[x]), float(r[y]), float(r[z]), float(r[depth]))
            for r in _read(out / "collar.csv")
        )
        sh, sd, sa, sp = p.survey
        surveys = tuple(
            SurveyStation(r[sh], float(r[sd]), float(r[sa]), _dip(p, float(r[sp])))
            for r in _read(out / "survey.csv")
        )
        h, f, t = p.interval
        assays = tuple(
            Assay(
                r[h],
                float(r[f]),
                float(r[t]),
                r[p.assay[0]],
                float(r[p.assay[1]]) if r[p.assay[1]] else None,
                float(r[p.assay[2]]) if r[p.assay[2]] else None,
                r[p.assay[3]],
            )
            for r in _read(out / "assay.csv")
        )
        liths = tuple(
            LithologyInterval(r[h], float(r[f]), float(r[t]), r[p.lithology[0]], r[p.lithology[1]])
            for r in _read(out / "lithology.csv")
        )
        bundle = bundle_of()
        return InteropBundle(
            DrillholeDatabase(collars, surveys, assays, liths), project=bundle.project
        )
