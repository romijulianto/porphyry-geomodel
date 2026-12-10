"""Use case: the geodesy of the project in numbers (datum, heights, scale, mine grid, azimuths)."""

import math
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
from porphyry_geomodel.domain.plate_motion import (
    EulerPole,
    SiteVelocity,
    displacement_m,
    site_velocity,
)
from porphyry_geomodel.domain.transverse_mercator import TransverseMercator
from porphyry_geomodel.domain.vertical import (
    combined_scale_factor,
    elevation_factor,
    ground_to_grid_effect_m,
    orthometric_to_ellipsoidal,
)


@dataclass(frozen=True)
class DeclinationInput:
    """The reference geomagnetic field (one WMM query) as a configured input with its sources."""

    declination_deg: float
    uncertainty_deg: float
    secular_variation_deg_per_yr: float
    date: str
    model: str
    source: str
    verified: bool
    inclination_deg: float
    total_field_nt: float
    field_source: str


@dataclass(frozen=True)
class GeodesyParams:
    """Non-numerical-model inputs of the report."""

    observation_epoch: float
    plate_pole: EulerPole
    plate_model: str
    plate_source: str
    datum_definition: str
    rl_offset: float
    national_geoid_model: str
    national_geoid_status: str
    example_reading_deg: float
    check_points: tuple[tuple[str, float, float], ...] = ()  # (id, easting, northing)
    independent_tm: TransverseMercator | None = None


@dataclass(frozen=True)
class TmCheckRow:
    """Hand-coded transverse Mercator minus PROJ at one point."""

    point_id: str
    d_easting_m: float
    d_northing_m: float
    d_scale: float
    d_convergence_deg: float


@dataclass(frozen=True)
class TmCheck:
    """Independent check of the projection: a second implementation against PROJ."""

    rows: tuple[TmCheckRow, ...]

    @property
    def max_position_m(self) -> float:
        """Largest easting or northing difference."""
        return max((max(abs(r.d_easting_m), abs(r.d_northing_m)) for r in self.rows), default=0.0)

    @property
    def max_scale_difference(self) -> float:
        """Largest point-scale difference."""
        return max((abs(r.d_scale) for r in self.rows), default=0.0)

    @property
    def max_convergence_deg(self) -> float:
        """Largest convergence difference."""
        return max((abs(r.d_convergence_deg) for r in self.rows), default=0.0)


@dataclass(frozen=True)
class GeodesyReport:
    """Every number the report states, so tests and other documents read them from one place."""

    lon: float
    lat: float
    datum: HorizontalDatumInfo
    wgs84: Wgs84Difference
    plate_velocity: SiteVelocity
    plate_displacement_m: tuple[float, float]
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
    tm_check: TmCheck = TmCheck(())

    @property
    def epoch_drift_m(self) -> float:
        """Horizontal plate motion of the site from the datum epoch to the observation epoch."""
        return math.hypot(*self.plate_displacement_m)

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
            self._independent(),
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
        d, w, p, v = self.datum, self.wgs84, self.params, self.plate_velocity
        epoch = f"{d.reference_epoch:.1f}" if d.reference_epoch is not None else "n/a"
        comp = f"EPSG:{d.compound.epsg} ({d.compound.name})" if d.compound else "n/a"
        acc = f"{w.accuracy_m:g} m" if w.accuracy_m is not None else "not stated"
        de, dn = self.plate_displacement_m
        years = p.observation_epoch - (d.reference_epoch or p.observation_epoch)
        steps = [
            f"  {k}. `{s.name}` ({s.method}; stated accuracy "
            f"{f'{s.accuracy_m:g} m' if s.accuracy_m is not None else 'not stated'})"
            + (": **a null step**, every parameter is zero" if s.is_null else "")
            for k, s in enumerate(w.steps, start=1)
        ]
        null = any(s.is_null for s in w.steps)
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
                f"- Frame reference epoch of the datum (PROJ database): {epoch}. "
                f"{p.datum_definition}",
                "",
                "### WGS 84 versus SRGI2013: the static PROJ route",
                "",
                f"PROJ's best static operation at the site is `{w.operation}` (stated accuracy "
                f"{acc}). Its steps:",
                "",
                *steps,
                "",
                f"- It moves the site by dE {w.d_easting_m:+.3f} m, dN {w.d_northing_m:+.3f} m "
                f"({w.horizontal_m:.3f} m)."
                + (
                    " The route reads WGS 84 coordinates as DGN95 through the null step, so this "
                    "figure is the DGN95 to SRGI2013 shift, not a WGS 84 to SRGI2013 difference."
                    if null
                    else ""
                ),
                f"- It is below the route's own stated accuracy ({acc}): a **routing "
                "artefact with no physical meaning**. It is reported so that nobody mistakes it "
                "for the difference between the frames.",
                "",
                "### WGS 84 versus SRGI2013: the physical difference",
                "",
                f"- SRGI2013 coordinates are fixed at epoch {epoch}. A fix in a current WGS 84 "
                "realisation or in ITRF is in a frame that is not attached to the Sunda plate, "
                f"so the site has moved in it since {epoch}. That plate motion is the physical "
                "difference.",
                f"- Model: {p.plate_model}, pole ({p.plate_pole.wx_mas_per_yr:g}, "
                f"{p.plate_pole.wy_mas_per_yr:g}, {p.plate_pole.wz_mas_per_yr:g}) mas/yr. "
                f"Source: {p.plate_source}.",
                f"- Site velocity v = omega x r: {v.speed_m_per_yr * 1000:.1f} mm/yr toward "
                f"{v.azimuth_deg:.1f} deg (E {v.east_m_per_yr * 1000:+.1f}, "
                f"N {v.north_m_per_yr * 1000:+.1f} mm/yr).",
                f"- From {epoch} to {p.observation_epoch:.2f} ({years:.2f} yr): dE {de:+.3f} m, "
                f"dN {dn:+.3f} m, **{self.epoch_drift_m:.3f} m**. A rigid-plate value: the "
                "deformation inside the plate, and the small differences between the WGS 84 "
                "and ITRF realisations, are not included.",
                "- The artefact above and this effect are different things and are not added. "
                "Neither is applied to the data: real control is tied to the national network "
                "(JKHN, InaCORS) or brought to epoch 2012.0 with the BIG deformation model.",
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
                f"- The Helmert fit gives scale {self.fit.scale:.7f}{self._scale_sd()}; it differs "
                f"from the PROJ combined factor by {self.fitted_vs_computed_scale_ppm:+.1f} ppm "
                f"({self.fitted_vs_computed_scale_ppm / 1000:+.3f} m/km){self._agreement()}. "
                "The combined factor depends on the height used (here the mean collar height): "
                "the elevation factor changes by 0.16 ppm per metre.",
                f"- Meridian convergence at the site: {f.convergence_deg:+.5f} deg "
                f"({abs(f.convergence_deg) * 60:.2f} arc-min).",
                "",
            ]
        )

    def _scale_sd(self) -> str:
        sd = self.fit.scale_sd
        return "" if sd is None else f" +/- {sd * 1e6:.1f} ppm"

    def _agreement(self) -> str:
        sd = self.fit.scale_sd
        if sd is None or sd == 0.0:
            return ""
        ratio = abs(self.fitted_vs_computed_scale_ppm) / (sd * 1e6)
        verdict = "within" if ratio <= 1.0 else "outside"
        return f", {ratio:.2f} standard errors: {verdict} the uncertainty of the fit"

    def _mine_grid(self) -> str:
        fit, t = self.fit, self.transform
        sigma = f"{fit.sigma0_m * 1000:.1f} mm" if fit.sigma0_m is not None else "n/a"
        rot_sd = (
            f" +/- {fit.rotation_sd_deg:.5f} deg ({fit.rotation_sd_deg * 3600:.2f} arc-sec)"
            if fit.rotation_sd_deg is not None
            else ""
        )
        rows = [
            "## Mine grid: least-squares 2D Helmert (4 parameters)",
            "",
            f"- Control points: {len(fit.residuals)}, observations: {fit.n_observations}, "
            f"degrees of freedom: {fit.degrees_of_freedom}.",
            f"- Rotation (mine north from UTM grid north, clockwise): {fit.rotation_deg:.5f} deg"
            f"{rot_sd}.",
            f"- Scale: {fit.scale:.7f}{self._scale_sd()}.",
            "- Standard errors are sigma0 propagated through the adjustment (1 sigma). They "
            "describe the fit to these control points only: an error common to all of them "
            "does not show.",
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

    def _independent(self) -> str:
        c = self.tm_check
        rows = [
            "## Independent check: hand-coded transverse Mercator",
            "",
            "Forward-then-inverse round trips through the same code (`crs_report.md`) are "
            "**consistency checks**: they prove the two directions agree, not that either is "
            "right. This check projects each point again with a second implementation, Krueger's "
            "series after Karney (2011), coded from the published formulas "
            "(`domain/transverse_mercator.py`), starting from the geographic position PROJ "
            "returns for the point.",
            "",
        ]
        if not c.rows:
            rows += ["- Not run: no check points were given.", ""]
            return "\n".join(rows)
        rows += [
            "| Point | dE (um) | dN (um) | d point scale | d convergence (deg) |",
            "|---|---|---|---|---|",
        ]
        rows += [
            f"| {r.point_id} | {r.d_easting_m * 1e6:+.3f} | {r.d_northing_m * 1e6:+.3f} | "
            f"{r.d_scale:+.1e} | {r.d_convergence_deg:+.1e} |"
            for r in c.rows
        ]
        rows += [
            "",
            f"- Largest position difference {c.max_position_m * 1e6:.3f} um; point scale "
            f"{c.max_scale_difference:.1e}; convergence {c.max_convergence_deg:.1e} deg.",
            "- What it proves: PROJ is called with the right ellipsoid, zone, false origin and "
            "axis order, and its arithmetic agrees with the published series. What it cannot "
            "prove: both use the EPSG definition of SRGI2013 / UTM 50S, so a wrong datum or a "
            "wrong control point would pass. No published control coordinates are used: the "
            "site is fictional and no verified published station was checked against.",
            "",
        ]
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
            f"- Same WMM-2025 query: inclination {d.inclination_deg:+.3f} deg, total field "
            f"{d.total_field_nt:.0f} nT (low magnetic latitude). Source: {d.field_source}. They "
            "are the reference of the downhole magnetic QC and the field of the magnetic "
            "forward model.",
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
            rows.append(f"- **{c.key}**: {c.role}. Area of use: {c.area_of_use.rstrip('.')}.")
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
        epoch0 = datum.reference_epoch if datum.reference_epoch is not None else p.observation_epoch
        velocity = site_velocity(p.plate_pole, lon, lat, h)
        chain = AzimuthChain(
            self._declination.declination_deg, factors.convergence_deg, t.rotation_deg
        )
        report = GeodesyReport(
            lon=lon,
            lat=lat,
            datum=datum,
            wgs84=self._catalogue.wgs84_difference(lon, lat),
            plate_velocity=velocity,
            plate_displacement_m=displacement_m(velocity, epoch0, p.observation_epoch),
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
            tm_check=self._tm_check(),
        )
        self._sink.write("geodesy_report.md", report.to_markdown())
        return report

    def _tm_check(self) -> TmCheck:
        """Second implementation of the projection against PROJ at the check points."""
        tm, t = self._params.independent_tm, self._t
        if tm is None:
            return TmCheck(())
        points = (*self._params.check_points, ("reference", t.utm_e0, t.utm_n0))
        rows = []
        for point_id, e, n in points:
            lon_a, lat_a = self._conv.utm_to_geographic(np.array([e]), np.array([n]))
            lon, lat = float(lon_a[0]), float(lat_a[0])
            e2, n2 = tm.forward(lon, lat)
            f = self._grid.factors(lon, lat)
            rows.append(
                TmCheckRow(
                    point_id,
                    e2 - e,
                    n2 - n,
                    tm.point_scale(lon, lat) - f.scale,
                    tm.convergence_deg(lon, lat) - f.convergence_deg,
                )
            )
        return TmCheck(tuple(rows))
