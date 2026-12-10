"""Use case: verify and report the CRS chain (mine grid, UTM, WGS 84, legacy datum)."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.application.gis_ports import (
    GeographicConverter,
    LegacyOperation,
    ReportFileSink,
)
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.drillhole import Collar
from porphyry_geomodel.domain.geodesy import to_dms

Array = NDArray[np.float64]


@dataclass(frozen=True)
class LegacyCollar:
    """A collar surveyed in the legacy datum and its transformed position."""

    hole_id: str
    legacy_easting: float
    legacy_northing: float
    utm_easting: float
    utm_northing: float
    lon: float
    lat: float
    datum_shift_m: float
    residual_m: float


@dataclass(frozen=True)
class CrsReport:
    """Round trip, legacy-datum shift and the named operation with its accuracy."""

    utm_epsg: int
    reference_lon: float
    reference_lat: float
    rotation_deg: float
    n_points: int
    roundtrip_max_error_m: float
    operation: LegacyOperation
    legacy_collars: tuple[LegacyCollar, ...]

    @property
    def datum_shift_range_m(self) -> tuple[float, float]:
        """Smallest and largest shift between the datum-aware and the datum-unaware result."""
        shifts = [c.datum_shift_m for c in self.legacy_collars]
        return (min(shifts), max(shifts)) if shifts else (0.0, 0.0)

    @property
    def datum_shift_text(self) -> str:
        """The shift range at centimetre resolution, one value when both ends round alike."""
        lo, hi = (f"{v:.2f}" for v in self.datum_shift_range_m)
        return f"{lo} m at every legacy collar" if lo == hi else f"{lo}-{hi} m"

    def to_markdown(self) -> str:
        """Human-readable report (synthetic, fictional location)."""
        lines = [
            "# CRS chain report",
            "",
            "SYNTHETIC DATA - FICTIONAL LOCATION. The placement below is a modelling choice,",
            "not a statement about any real tenement.",
            "",
            f"- Chain: mine grid -> SRGI2013 / UTM (EPSG:{self.utm_epsg}) -> WGS 84 (EPSG:4326); "
            "SRGI2013 is the datum of the deliverables (see geodesy_report.md)",
            f"- Mine-grid rotation: {self.rotation_deg:g} deg "
            "(mine north, clockwise from UTM north)",
            f"- Reference point (SRGI2013): lon {to_dms(self.reference_lon, is_latitude=False)}, "
            f"lat {to_dms(self.reference_lat, is_latitude=True)}",
            f"- Round trip mine -> UTM -> WGS 84 -> UTM -> mine over {self.n_points} collars: "
            f"max error {self.roundtrip_max_error_m * 1000:.6f} mm (limit 1 mm). A consistency "
            "check of the code path (the inverse undoes the forward), not an accuracy check: "
            "accuracy comes from the survey and from the stated accuracy of each operation",
            "",
            "## Legacy datum",
            "",
            f"- Operation: {self.operation.name} ({self.operation.authority_code})",
            f"- Stated accuracy: {self.operation.accuracy_m:g} m",
            f"- From {self.operation.source_crs} to {self.operation.target_crs}",
            f"- Reading the legacy grid numbers as SRGI2013 / UTM grid numbers (no datum "
            f"transformation) would misplace collars by {self.datum_shift_text}. This grid shift "
            "holds the datum shift plus the grid difference that comes from projecting on the "
            "legacy ellipsoid instead of WGS 84, so it is larger than the datum-only shift of the "
            "same datum in geodesy_report.md (geographic coordinates read as SRGI2013, both "
            "projected on WGS 84).",
            "- Legacy coordinates here are synthetic: generated with the inverse of the same",
            "  operation, so the residual proves wiring and sign, not the operation's accuracy;",
            f"  the real uncertainty is the stated {self.operation.accuracy_m:g} m.",
            "",
            "| hole | legacy E | legacy N | UTM E | UTM N | shift (m) | residual (mm) |",
            "|---|---|---|---|---|---|---|",
        ]
        lines.extend(
            f"| {c.hole_id} | {c.legacy_easting:.2f} | {c.legacy_northing:.2f} | "
            f"{c.utm_easting:.2f} | {c.utm_northing:.2f} | {c.datum_shift_m:.2f} | "
            f"{c.residual_m * 1000:.4f} |"
            for c in self.legacy_collars
        )
        return "\n".join(lines) + "\n"


class ReportCrsChain:
    """Round-trip the collars through every CRS and transform a few legacy collars."""

    def __init__(
        self,
        repository: DrillholeRepository,
        transform: MineGridTransform,
        converter: GeographicConverter,
        sink: ReportFileSink,
        n_legacy: int = 6,
    ) -> None:
        """Wire the collar source, the transform, the projection adapter and the report sink."""
        self._repository = repository
        self._transform = transform
        self._converter = converter
        self._sink = sink
        self._n_legacy = n_legacy

    def execute(self) -> CrsReport:
        """Compute the report and write ``crs_report.md``."""
        t, conv = self._transform, self._converter
        collars = sorted(
            {c.hole_id: c for c in self._repository.load().collars}.values(),
            key=lambda c: c.hole_id,
        )
        x = np.array([c.x for c in collars])
        y = np.array([c.y for c in collars])
        e, n = t.to_utm(x, y)
        lon, lat = conv.utm_to_wgs84(e, n)
        e2, n2 = conv.wgs84_to_utm(lon, lat)
        x2, y2 = t.from_utm(e2, n2)
        roundtrip = float(np.max(np.hypot(x2 - x, y2 - y))) if len(x) else 0.0
        ref_e, ref_n = t.to_utm(t.mine_e0, t.mine_n0)
        ref_lon, ref_lat = conv.utm_to_geographic(np.atleast_1d(ref_e), np.atleast_1d(ref_n))
        legacy = self._legacy_collars(collars, e, n)
        report = CrsReport(
            utm_epsg=conv.utm_epsg,
            reference_lon=float(ref_lon[0]),
            reference_lat=float(ref_lat[0]),
            rotation_deg=t.rotation_deg,
            n_points=len(collars),
            roundtrip_max_error_m=roundtrip,
            operation=conv.legacy_operation(),
            legacy_collars=legacy,
        )
        self._sink.write("crs_report.md", report.to_markdown())
        return report

    def _legacy_collars(
        self, collars: list[Collar], e: Array, n: Array
    ) -> tuple[LegacyCollar, ...]:
        if not collars:
            return ()
        conv = self._converter
        idx = np.unique(np.linspace(0, len(collars) - 1, self._n_legacy).round().astype(int))
        out: list[LegacyCollar] = []
        for i in idx:
            le, ln = conv.utm_to_legacy(np.array([e[i]]), np.array([n[i]]))
            ue, un = conv.legacy_to_utm(le, ln)
            ne, nn = conv.naive_legacy_to_utm(le, ln)
            lon, lat = conv.utm_to_wgs84(ue, un)
            out.append(
                LegacyCollar(
                    hole_id=collars[i].hole_id,
                    legacy_easting=float(le[0]),
                    legacy_northing=float(ln[0]),
                    utm_easting=float(ue[0]),
                    utm_northing=float(un[0]),
                    lon=float(lon[0]),
                    lat=float(lat[0]),
                    datum_shift_m=float(np.hypot(ue[0] - ne[0], un[0] - nn[0])),
                    residual_m=float(np.hypot(ue[0] - e[i], un[0] - n[i])),
                )
            )
        return tuple(out)
