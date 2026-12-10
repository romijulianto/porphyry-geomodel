"""Use case: the geodesy of the project in numbers (datum, heights, scale, mine grid, azimuths)."""

from dataclasses import dataclass

import numpy as np

from porphyry_geomodel.application.geodesy_ports import (
    DatumCatalogue,
    GeoidModel,
    GeoidValue,
    GridFactors,
    GridGeometry,
    HorizontalDatumInfo,
    LegacyCase,
    Wgs84Difference,
)
from porphyry_geomodel.application.gis_ports import GeographicConverter, ReportFileSink
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.domain.azimuth import AzimuthChain, InstrumentKind
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.geodesy import to_dms
from porphyry_geomodel.domain.helmert import HelmertFit
from porphyry_geomodel.domain.vertical import (
    combined_scale_factor,
    elevation_factor,
    ground_to_grid_effect_m,
    orthometric_to_ellipsoidal,
)


@dataclass(frozen=True)
class DeclinationInput:
    """Magnetic declination as a configured input with its date and source."""

    declination_deg: float
    uncertainty_deg: float
    secular_variation_deg_per_yr: float
    date: str
    model: str
    source: str
    verified: bool
    inclination_deg: float
    inclination_note: str


@dataclass(frozen=True)
class GeodesyParams:
    """Non-numerical-model inputs of the report."""

    observation_epoch: float
    plate_rate_m_per_yr: float
    rl_offset: float
    national_geoid_model: str
    national_geoid_status: str
    example_reading_deg: float


@dataclass(frozen=True)
class GeodesyReport:
    """Every number the report states, so tests and other documents read them from one place."""

    lon: float
    lat: float
    datum: HorizontalDatumInfo
    wgs84: Wgs84Difference
    epoch_drift_m: float
    elevation_m: float
    geoid: GeoidValue
    ellipsoidal_height_m: float
    factors: GridFactors
    elevation_factor: float
    combined_factor: float
    fit: HelmertFit
    transform: MineGridTransform
    chain: AzimuthChain
    declination: DeclinationInput
    legacy: tuple[LegacyCase, ...]
    params: GeodesyParams

    @property
    def fitted_vs_computed_scale_ppm(self) -> float:
        """Fitted mine-grid scale minus the PROJ combined factor, in parts per million."""
        return (self.fit.scale - self.combined_factor) * 1e6

    def effect_per_km_m(self, factor: float) -> float:
        """Grid minus ground for 1 km of ground distance."""
        return ground_to_grid_effect_m(factor, 1000.0)

    def to_markdown(self) -> str:
        """The full report (synthetic, fictional location)."""
        sections = [
            self._head(),
            self._datum(),
            self._vertical(),
            self._scale(),
            self._mine_grid(),
            self._azimuth(),
            self._legacy_table(),
        ]
        return "\n".join(sections)

    # ------------------------------------------------------------------ sections
    def _head(self) -> str:
        return "\n".join(
            [
                "# Geodesy report",
                "",
                "SYNTHETIC DATA - FICTIONAL LOCATION. Numbers below are computed for the fictional",
                f"site at {to_dms(self.lon, is_latitude=False, decimals=1)}, "
                f"{to_dms(self.lat, is_latitude=True, decimals=1)} (SRGI2013).",
                "",
            ]
        )

    def _datum(self) -> str:
        d, w = self.datum, self.wgs84
        epoch = f"{d.reference_epoch:.1f}" if d.reference_epoch is not None else "n/a"
        comp = f"EPSG:{d.compound.epsg} ({d.compound.name})" if d.compound else "n/a"
        acc = f"{w.accuracy_m:g} m" if w.accuracy_m is not None else "not stated"
        total = w.horizontal_m + self.epoch_drift_m
        return "\n".join(
            [
                "## Horizontal datum: SRGI2013",
                "",
                "| Role | EPSG | Name |",
                "|---|---|---|",
                f"| Geographic 2D | {d.geographic_2d.epsg} | {d.geographic_2d.name} |",
                f"| Geographic 3D | {d.geographic_3d.epsg} | {d.geographic_3d.name} |",
                f"| Geocentric | {d.geocentric.epsg} | {d.geocentric.name} |",
                f"| Projected (deliverables) | {d.projected.epsg} | {d.projected.name} |",
                f"| Compound (national) | - | {comp} |",
                "",
                f"- Frame reference epoch of the datum: {epoch}.",
                f"- WGS 84 versus SRGI2013 at the site, static EPSG operation "
                f"`{w.operation}` (stated accuracy {acc}): "
                f"dE {w.d_easting_m:+.3f} m, dN {w.d_northing_m:+.3f} m, "
                f"{w.horizontal_m:.3f} m horizontal.",
                f"- Epoch: SRGI2013 is fixed at {epoch}; WGS 84 as used by GNSS is "
                "time-dependent. PROJ applies the static operation and no epoch. At "
                f"{self.params.observation_epoch:.2f} a point on the Sunda plate has moved about "
                f"{self.params.plate_rate_m_per_yr * 100:.0f} cm/yr x "
                f"{self.params.observation_epoch - (d.reference_epoch or 0.0):.1f} yr = "
                f"{self.epoch_drift_m:.2f} m (order of magnitude, rate to verify), so a GNSS fix "
                "in "
                f"WGS 84 at the survey epoch can differ from SRGI2013 by about {total:.2f} m, "
                "well above the 0.18 m of the static operation. Real control must be "
                "adjusted to the national network (JKHN) or transformed with the BIG velocity "
                "model.",
                "",
            ]
        )

    def _vertical(self) -> str:
        g = self.geoid
        acc = f"{g.accuracy_m:g} m" if g.accuracy_m is not None else "not stated"
        rl = self.params.rl_offset
        return "\n".join(
            [
                "## Vertical datum",
                "",
                f"- Elevation in all layers is **orthometric height H** (above the geoid), "
                f"EGM2008 (EPSG:{g.vertical_epsg}, {g.model}). GNSS measures **ellipsoidal "
                "height h**; the two differ by the geoid undulation N: h = H + N.",
                f"- Geoid undulation at the site (`{g.source}`, stated {acc}): "
                f"N = {g.undulation_m:+.3f} m. Grid: `us_nga_egm08_25.tif` from "
                "cdn.proj.org (public domain, derived from NGA work); the repository holds a "
                "crop (`data/reference/proj`).",
                f"- Mean collar elevation H = {self.elevation_m:.2f} m, so h = "
                f"{self.elevation_m:.2f} + {g.undulation_m:.3f} = "
                f"{self.ellipsoidal_height_m:.2f} m. A GNSS height used as an elevation without "
                f"subtracting N would be {g.undulation_m:.1f} m too high.",
                f"- RL = elevation + {rl:g} m, where elevation is the orthometric height above "
                "EGM2008. RL has no physical meaning of its own; it only keeps levels positive. "
                f"A level of RL {self.elevation_m + rl:.1f} m means H = {self.elevation_m:.1f} m.",
                "- 3D layers carry the vertical datum in `meta_layer.vertical_datum` (EPSG:9490 "
                "+ EPSG:3855 as an ad-hoc compound CRS, not an EPSG-registered one).",
                f"- National model: {self.params.national_geoid_model}. "
                f"{self.params.national_geoid_status}",
                "",
            ]
        )

    def _scale(self) -> str:
        f = self.factors
        return "\n".join(
            [
                "## Scale factor: ground versus grid",
                "",
                "| Factor | Value | Effect per km (grid minus ground) |",
                "|---|---|---|",
                f"| Grid scale k (UTM, from PROJ) | {f.scale:.7f} | "
                f"{self.effect_per_km_m(f.scale):+.3f} m |",
                f"| Elevation factor R/(R+h), R = {f.radius_m / 1000:.1f} km | "
                f"{self.elevation_factor:.7f} | "
                f"{self.effect_per_km_m(self.elevation_factor):+.3f} m |",
                f"| Combined (grid x elevation) | {self.combined_factor:.7f} | "
                f"{self.effect_per_km_m(self.combined_factor):+.3f} m |",
                "",
                "- Choice: the mine grid is a **ground-scaled** grid (distances measured on the "
                "ground are the mine-grid distances), so mine -> UTM multiplies by the combined "
                f"factor: {self.effect_per_km_m(self.combined_factor) * 100:+.1f} cm per km of "
                "ground distance. A grid-scaled mine grid (scale 1) would be consistent with the "
                "UTM grid but its distances would disagree with tape and total-station "
                "distances by the same amount. The fitted transform below confirms the scale "
                "from the control points.",
                f"- The Helmert fit gives scale {self.fit.scale:.7f}; it differs from the PROJ "
                f"combined factor by {self.fitted_vs_computed_scale_ppm:+.1f} ppm "
                f"({self.fitted_vs_computed_scale_ppm / 1000:+.3f} m/km).",
                f"- Meridian convergence at the site: {f.convergence_deg:+.5f} deg "
                f"({abs(f.convergence_deg) * 60:.2f} arc-min).",
                "",
            ]
        )

    def _mine_grid(self) -> str:
        fit, t = self.fit, self.transform
        sigma = f"{fit.sigma0_m * 1000:.1f} mm" if fit.sigma0_m is not None else "n/a"
        rows = [
            "## Mine grid: least-squares 2D Helmert (4 parameters)",
            "",
            f"- Control points: {len(fit.residuals)}, observations: {fit.n_observations}, "
            f"degrees of freedom: {fit.degrees_of_freedom}.",
            f"- Rotation (mine north from UTM grid north, clockwise): {fit.rotation_deg:.5f} deg.",
            f"- Scale: {fit.scale:.7f}.",
            f"- Fitted reference point: mine ({t.mine_e0:.1f}, {t.mine_n0:.1f}) = "
            f"UTM ({t.utm_e0:.3f}, {t.utm_n0:.3f}).",
            f"- Residual RMS: {fit.rms_m * 1000:.1f} mm; sigma0: {sigma}. The control table is "
            "synthetic: positions with centimetre survey noise, so these are the noise the fit "
            "sees, not a field result.",
            "",
            "| Point | dE (mm) | dN (mm) | Horizontal (mm) |",
            "|---|---|---|---|",
        ]
        rows += [
            f"| {r.point_id} | {r.d_easting * 1000:+.1f} | {r.d_northing * 1000:+.1f} | "
            f"{r.horizontal_m * 1000:.1f} |"
            for r in fit.residuals
        ]
        rows.append("")
        return "\n".join(rows)

    def _azimuth(self) -> str:
        c, d, p = self.chain, self.declination, self.params
        verified = "read from the official calculator" if d.verified else "ILLUSTRATIVE"
        rows = [
            "## Azimuth chain",
            "",
            "instrument -> true -> UTM grid -> mine grid",
            "",
            f"- Declination {d.declination_deg:+.3f} deg east (+/- {d.uncertainty_deg:.3f}, "
            f"{d.secular_variation_deg_per_yr:+.4f} deg/yr), model {d.model}, date {d.date}; "
            f"{verified}. Source: {d.source}.",
            f"- Grid convergence (pyproj): {c.convergence_deg:+.5f} deg; "
            f"mine rotation {c.mine_rotation_deg:.4f} deg.",
            f"- Magnetic inclination about {d.inclination_deg:g} deg ({d.inclination_note}): "
            "low magnetic latitude.",
            "- Magnetic tools in magnetite-rich porphyry: the local field is distorted by the "
            "rock itself, far more than the model declination or its uncertainty; gyro "
            "(true-north) surveys are preferred for the downhole survey of such holes.",
            "",
            "| Instrument | Reading | True | UTM grid | Mine grid |",
            "|---|---|---|---|---|",
        ]
        for kind in (InstrumentKind.MAGNETIC, InstrumentKind.GYRO):
            r = p.example_reading_deg
            true = c.to_true(r, kind)
            grid = c.true_to_grid(true)
            rows.append(
                f"| {kind.value} | {r:.3f} | {true:.3f} | {grid:.3f} | {c.grid_to_mine(grid):.3f} |"
            )
        rows.append("")
        return "\n".join(rows)

    def _legacy_table(self) -> str:
        rows = [
            "## Legacy datums at the site",
            "",
            "Each operation is chosen from the PROJ candidates (area of use first, then stated "
            "accuracy). Shift = misplacement if the legacy coordinates were read as SRGI2013.",
            "",
            "| Datum | EPSG (geographic / projected) | Operation (code) | Accuracy "
            "| Site in area bbox | Shift at site | Point scale |",
            "|---|---|---|---|---|---|---|",
        ]
        for c in self.legacy:
            acc = f"{c.accuracy_m:.1f} m" if c.accuracy_m is not None else "not stated"
            rows.append(
                f"| {c.geographic.name} / {c.projected.name} | {c.geographic.epsg} / "
                f"{c.projected.epsg} | {c.operation} ({c.authority_code}) | {acc} | "
                f"{'yes' if c.site_in_area_bbox else 'no'} | {c.shift_m:.2f} m | "
                f"{c.point_scale_at_site:.6f} |"
            )
        rows.append("")
        for c in self.legacy:
            rows.append(f"- **{c.key}**: {c.role}. Area of use: {c.area_of_use}.")
            if c.caveat:
                rows.append(f"  Caveat: {c.caveat}")
        rows.append("")
        return "\n".join(rows)


class ReportGeodesy:
    """Collect the geodesy numbers of the site and write ``geodesy_report.md``."""

    def __init__(
        self,
        repository: DrillholeRepository,
        fit: HelmertFit,
        transform: MineGridTransform,
        converter: GeographicConverter,
        grid: GridGeometry,
        geoid: GeoidModel,
        catalogue: DatumCatalogue,
        declination: DeclinationInput,
        params: GeodesyParams,
        sink: ReportFileSink,
    ) -> None:
        """Wire the sources, the fitted transform and the ports."""
        self._repository, self._fit, self._t = repository, fit, transform
        self._conv, self._grid, self._geoid, self._catalogue = converter, grid, geoid, catalogue
        self._declination, self._params, self._sink = declination, params, sink

    def execute(self) -> GeodesyReport:
        """Compute every number and write the markdown."""
        t, conv, p = self._t, self._conv, self._params
        lon_a, lat_a = conv.utm_to_geographic(np.array([t.utm_e0]), np.array([t.utm_n0]))
        lon, lat = float(lon_a[0]), float(lat_a[0])
        collars = self._repository.load().collars
        elevation = float(np.mean([c.z for c in collars])) - p.rl_offset if collars else 0.0
        geoid = self._geoid.undulation(lon, lat)
        h = orthometric_to_ellipsoidal(elevation, geoid.undulation_m)
        factors = self._grid.factors(lon, lat)
        ef = elevation_factor(h, factors.radius_m)
        datum = self._catalogue.horizontal_datum()
        epoch0 = datum.reference_epoch or 0.0
        chain = AzimuthChain(
            self._declination.declination_deg, factors.convergence_deg, t.rotation_deg
        )
        report = GeodesyReport(
            lon=lon,
            lat=lat,
            datum=datum,
            wgs84=self._catalogue.wgs84_difference(lon, lat),
            epoch_drift_m=p.plate_rate_m_per_yr * max(p.observation_epoch - epoch0, 0.0),
            elevation_m=elevation,
            geoid=geoid,
            ellipsoidal_height_m=h,
            factors=factors,
            elevation_factor=ef,
            combined_factor=combined_scale_factor(factors.scale, ef),
            fit=self._fit,
            transform=t,
            chain=chain,
            declination=self._declination,
            legacy=tuple(self._catalogue.legacy_cases(lon, lat)),
            params=p,
        )
        self._sink.write("geodesy_report.md", report.to_markdown())
        return report
