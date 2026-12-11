"""Settings of the GIS, geoscience-database, targeting, mapping and field use cases (Phase 4a)."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.infrastructure.synthetic.surface_config import SurfaceSurveyConfig


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ControlPointSettings(_Model):
    """A control station surveyed in the mine grid and in SRGI2013 / UTM (synthetic, with noise)."""

    point_id: str
    mine_x: float
    mine_y: float
    utm_e: float
    utm_n: float


def _default_control_points() -> list[ControlPointSettings]:
    """Five synthetic stations, generated with rotation 27 deg, scale 1.0001775 and 1-2 cm noise.

    The least-squares fit recovers scale 1.0001765 +/- 4.1 ppm (1 sigma), so the generating scale
    and the PROJ combined factor (1.0001764 at the mean collar height) both lie within it.
    """
    rows = [
        ("CP01", 9099.999, 19199.995, 268834.700, 9779695.765),
        ("CP02", 10850.004, 19250.019, 270416.919, 9778945.674),
        ("CP03", 10949.995, 20820.016, 271218.968, 9780299.378),
        ("CP04", 9149.991, 20899.999, 269651.200, 9781188.026),
        ("CP05", 10039.997, 20029.991, 270049.248, 9780008.572),
    ]
    return [
        ControlPointSettings(point_id=r[0], mine_x=r[1], mine_y=r[2], utm_e=r[3], utm_n=r[4])
        for r in rows
    ]


class LegacyDatumSettings(_Model):
    """A legacy datum relevant to the site: its geographic and projected EPSG codes and a caveat."""

    key: str
    role: str
    geographic_epsg: int
    projected_epsg: int
    caveat: str = ""


def _default_legacy_datums() -> list[LegacyDatumSettings]:
    return [
        LegacyDatumSettings(
            key="id74",
            role="Indonesian Datum 1974: pre-1996 national surveys and many old maps (kept as the example case)",
            geographic_epsg=4238,
            projected_epsg=23890,
        ),
        LegacyDatumSettings(
            key="gunung_segara",
            role="Gunung Segara (EPSG name 'Segara'): old Kalimantan oil, gas and mining surveys",
            geographic_epsg=4613,
            projected_epsg=2933,
            caveat=(
                "The EPSG area of use is the east-Kalimantan coastal belt; the synthetic site is "
                "interior Central Kalimantan, so the stated accuracy is an extrapolation."
            ),
        ),
        LegacyDatumSettings(
            key="dgn95_utm",
            role="DGN95: national datum 1996-2013, UTM grid",
            geographic_epsg=4755,
            projected_epsg=23880,
        ),
        LegacyDatumSettings(
            key="dgn95_tm3",
            role="DGN95 / TM-3 zone 50.1: the grid of BPN cadastral land parcels",
            geographic_epsg=4755,
            projected_epsg=23837,
            caveat=(
                "Parcel areas and distances are on the TM-3 grid (point scale 0.9999 at its "
                "central meridian), not on the UTM grid of the permit."
            ),
        ),
    ]


class CrsSettings(_Model):
    """CRS chain. The placement of the mine grid is FICTIONAL.

    The horizontal datum is SRGI2013 (EPSG:9470 geographic, EPSG:9490 / UTM zone 50S). The mine
    grid is not defined by one point: it is the least-squares 2D Helmert fit to the control
    points below (stations surveyed in both systems; the table is synthetic, with centimetre
    noise). The reference point of the fitted transform is the deposit centre
    (``synth.mine_grid.centre_*``); RL offset also comes from ``synth.mine_grid``.
    """

    utm_epsg: int = 9490  # SRGI2013 / UTM zone 50S
    geographic_2d_epsg: int = 9470  # SRGI2013
    geographic_3d_epsg: int = 9469
    geocentric_epsg: int = 9468
    compound_epsg: int | None = 20043  # SRGI2013 + INAGeoid2020 v2 height (national compound CRS)
    control_points: list[ControlPointSettings] = Field(default_factory=_default_control_points)
    utm_zone: int = 50  # the zone of utm_epsg, for the hand-coded projection check
    utm_south: bool = True
    observation_epoch: float = 2026.94  # decimal year of the GNSS survey (the report date)
    datum_definition: str = (
        "Peraturan BIG 13/2021, Pasal 1 angka 5: SRGI2013 uses the global reference frame ITRF "
        "2008, with coordinates computed at reference epoch 2012.0 or their updates "
        "(https://peraturan.bpk.go.id/Download/211445/Peraturan%20BIG%20Nomor%2013%20Tahun%202021.pdf"
        ", read 2026-12-10)."
    )
    # Rotation pole of the Sunda plate, Cartesian, milliarcseconds per year (ITRF2008-PMM)
    plate_pole_mas_per_yr: tuple[float, float, float] = (0.047, -1.000, 0.975)
    plate_model: str = "ITRF2008 plate motion model (ITRF2008-PMM), Sunda plate (SUND)"
    plate_source: str = (
        "Altamimi, Metivier and Collilieux (2012), ITRF2008 plate motion model, J. Geophys. Res. "
        "117, B07402, doi:10.1029/2011JB008930, as distributed in PROJ's data file ITRF2008 "
        "(https://raw.githubusercontent.com/OSGeo/PROJ/master/data/ITRF2008, line <SUND>, read "
        "2026-12-11); the paper's table itself was not re-read (the publisher and archive copies "
        "refused automated access). BIG publishes its deformation model as a method and a tool, "
        "with no velocity values in text (https://srgi.big.go.id/page/model-deformasi, read "
        "2026-12-11)"
    )
    legacy_geographic_epsg: int = 4238  # ID74
    legacy_projected_epsg: int = 23890  # ID74 / UTM zone 50S
    legacy_operation_name: str = "ID74 to DGN95 (1)"
    legacy_datums: list[LegacyDatumSettings] = Field(default_factory=_default_legacy_datums)
    n_legacy_collars: int = 6
    roundtrip_tolerance_m: float = 0.001


class VerticalSettings(_Model):
    """Vertical datum: orthometric elevations on the EGM2008 geoid, evaluated through PROJ."""

    vertical_epsg: int = 3855  # EGM2008 height
    grid_dir: Path = Path("data/reference/proj")  # holds us_nga_egm08_25.tif (crop, public domain)
    national_model: str = "INAGeoid2020 version 2.0 (BIG)"
    national_model_status: str = (
        "National geoid of Indonesia (BIG Decree 81/2020; SRGI regulation BIG 13/2021). "
        "srgi.big.go.id lists version 2.0 as the current one (gravity data to 2021, stated "
        "accuracy 5-28 cm by region). EPSG registers v1 (EPSG:9471) and v2 (EPSG:20036) with the "
        "grids INAGEOID2020v1.gtx and INAGEOID2020v2.gtx, which PROJ does not distribute and BIG "
        "supplies on request, so this project uses EGM2008. Verify the current version before "
        "real work."
    )


class AzimuthSettings(_Model):
    """Reference geomagnetic field at the site and the reference azimuths of the survey conventions.

    One WMM-2025 query gives the declination, the inclination and the total field, each with its
    secular variation. They are configured inputs with their date and source (they change with
    time and with the model). ``verified`` says whether the values were read from an official
    calculator. The declination reduces magnetic readings to true north; the inclination and total
    field are the reference of the downhole magnetic QC and drive the magnetic forward model.
    """

    declination_deg: float = 0.286  # east positive
    declination_uncertainty_deg: float = 0.293
    secular_variation_deg_per_yr: float = -0.0105
    inclination_deg: float = -18.999  # down positive: the field points up south of the equator
    inclination_rate_deg_per_yr: float = 7.0 / 60.0  # +7.0 arcmin/yr
    total_field_nt: float = 42080.0
    total_field_rate_nt_per_yr: float = -13.4
    date: str = "2026-12-10"
    model: str = "WMM-2025"
    source: str = (
        "NOAA NCEI geomagnetic calculator (calculateDeclination API), WMM-2025, queried "
        "2026-12-10 at 1.989 S 114.932 E, elevation 0 km"
    )
    field_source: str = (
        "BGS geomagnetic web service, WMM-2025 "
        "(https://geomag.bgs.ac.uk/web_service/GMModels/wmm/2025/?latitude=-1.989"
        "&longitude=114.932&altitude=0&date=2026-12-10&format=json), queried 2026-12-10: "
        "D 0.286, I -18.999, F 42080 nT; SV D -0.6 arcmin/yr, I +7.0 arcmin/yr, F -13.4 nT/yr"
    )
    verified: bool = True
    example_reading_deg: float = 315.0  # an instrument azimuth used in the report examples


class GeoDbSettings(_Model):
    """Project GeoPackage and the optional PostGIS target."""

    gpkg_name: str = "porphyry_geomodel.gpkg"
    trace_step_m: float = 10.0
    created: str | None = None  # ISO date for layer metadata; today when omitted
    postgis_dsn_env: str = "PGM_POSTGIS_URL"  # the DSN is read from this environment variable


class TargetingSettings(_Model):
    """Fuzzy prospectivity parameters (expert weights, set before looking at the validation)."""

    weights: dict[str, float] = {
        "geochem": 0.35,
        "magnetic": 0.25,
        "contact": 0.30,
        "structure": 0.10,
    }
    gamma: float = 0.8
    geochem_z_low: float = 0.5
    geochem_z_high: float = 3.0
    mag_low_nt: float = 20.0  # TMI ramp, used only when ``magnetic_evidence == "tmi"``
    mag_high_nt: float = 250.0
    magnetic_evidence: str = "analytic_signal"  # "analytic_signal" (low latitude) or "tmi"
    as_low_nt_m: float = 0.3  # analytic-signal amplitude ramp (nT/m): membership 0 ...
    as_high_nt_m: float = 1.5  # ... and 1
    contact_zero_m: float = 300.0
    structure_zero_m: float = 400.0
    threshold: float = 0.5
    min_area_ha: float = 1.0
    max_targets: int = 5
    truth_cu_threshold_pct: float = 0.30  # true footprint: mean Cu above this ...
    truth_window_m: float = 100.0  # ... in the top 100 m below the stock apex
    min_auc: float = 0.80
    cv_block_m: float = 100.0  # edge of a spatial block for the blocked cross-validation
    cv_folds: int = 4
    cv_buffer_blocks: int = 0  # blocks around a test block removed from the training set
    cv_seed: int = 20261210
    bootstrap_n: int = 2000  # resamples of the seeded AUC bootstrap interval (AC81)


class PermitSettings(_Model):
    """A fictional IUP-style exploration permit (WIUP practice): rectilinear on SRGI2013.

    Every side runs along a parallel or a meridian, so the polygon is defined by its corner
    coordinates in degrees, minutes and seconds on SRGI2013, listed clockwise from the SW corner.
    """

    permit_id: str = "IUP-EXP-0001-FICTIONAL"
    vertices_dms: list[tuple[str, str]] = [
        ("114°55'20\"E", "1°59'55\"S"),
        ("114°55'20\"E", "1°58'45\"S"),
        ("114°56'15\"E", "1°58'45\"S"),
        ("114°56'15\"E", "1°59'05\"S"),
        ("114°56'40\"E", "1°59'05\"S"),
        ("114°56'40\"E", "1°59'55\"S"),
    ]
    densify_m: float = 50.0  # edge points added so the grid polygon follows parallels


class OverlayPolygonSettings(_Model):
    """A synthetic overlay polygon; ``ring`` offsets (east, north) are UTM grid metres from the
    prospect reference point."""

    zone_id: str
    code: str
    name: str
    ring: list[tuple[float, float]]
    ppkh_status: str = ""  # forest only: forest-area use approval (PPKH) status (synthetic)


class ParcelSettings(_Model):
    """A synthetic land parcel quoted in TM-3 grid coordinates (BPN practice), metres."""

    parcel_id: str
    holder_type: str
    ring_tm3: list[tuple[float, float]]


def _rect(e0: float, n0: float, e1: float, n1: float) -> list[tuple[float, float]]:
    return [(e0, n0), (e0, n1), (e1, n1), (e1, n0)]


class OverlaySettings(_Model):
    """Synthetic constraint layers for the overlap analysis (all fictional, labelled synthetic)."""

    parcel_epsg: int = 23837  # DGN95 / Indonesia TM-3 zone 50.1
    forest: list[OverlayPolygonSettings] = [
        OverlayPolygonSettings(
            zone_id="KH-01",
            code="HPT",
            name="Limited production forest (synthetic)",
            ring=_rect(-1600.0, 200.0, -700.0, 1400.0),
            ppkh_status="REQUIRED_NOT_HELD",
        ),
        OverlayPolygonSettings(
            zone_id="KH-02",
            code="HP",
            name="Production forest with a forest-area use approval (synthetic PPKH case)",
            ring=_rect(-700.0, 600.0, -150.0, 1400.0),
            ppkh_status="APPROVED_SYNTHETIC",
        ),
        OverlayPolygonSettings(
            zone_id="KH-03",
            code="HL",
            name="Protection forest (synthetic): open-pit mining prohibited",
            ring=_rect(900.0, -1400.0, 1700.0, -500.0),
            ppkh_status="OPEN_PIT_PROHIBITED",
        ),
    ]
    # Zones of one kind never overlap, so the classes add up to the permit area. The river
    # margin (RT-03) is a band between the mining and plantation zones on either side of it.
    # Its 90 m width is illustrative: no river-margin (sempadan sungai) regulation was checked
    # for it. The constrained pit shell treats it as the river buffer (spec 005 AC85).
    spatial_plan: list[OverlayPolygonSettings] = [
        OverlayPolygonSettings(
            zone_id="RT-01",
            code="MIN",
            name="Mining allocation zone (synthetic RTRW-style)",
            ring=_rect(-900.0, -330.0, 600.0, 700.0),
        ),
        OverlayPolygonSettings(
            zone_id="RT-02",
            code="MIN",
            name="Mining allocation zone (synthetic RTRW-style)",
            ring=_rect(-900.0, -800.0, 600.0, -420.0),
        ),
        OverlayPolygonSettings(
            zone_id="RT-03",
            code="PROT",
            name="River margin protection zone (synthetic)",
            ring=[(-1500.0, -420.0), (-1500.0, -330.0), (1700.0, -330.0), (1700.0, -420.0)],
        ),
        OverlayPolygonSettings(
            zone_id="RT-04",
            code="PLANT",
            name="Plantation and agriculture zone (synthetic)",
            ring=_rect(600.0, -330.0, 1700.0, 1500.0),
        ),
        OverlayPolygonSettings(
            zone_id="RT-05",
            code="PLANT",
            name="Plantation and agriculture zone (synthetic)",
            ring=_rect(600.0, -1400.0, 1700.0, -420.0),
        ),
    ]
    neighbour: list[OverlayPolygonSettings] = [
        OverlayPolygonSettings(
            zone_id="NB-01",
            code="IUP_EXP",
            name="IUP-EXP-0002-FICTIONAL (neighbouring exploration permit, synthetic)",
            ring=_rect(1250.0, -1500.0, 2600.0, 250.0),
        ),
    ]
    parcels: list[ParcelSettings] = [
        ParcelSettings(
            parcel_id="SYN-P001",
            holder_type="community",
            ring_tm3=[
                (135942.16, 1279368.27),
                (135942.29, 1279508.22),
                (136082.25, 1279508.09),
                (136082.12, 1279368.14),
            ],
        ),
        ParcelSettings(
            parcel_id="SYN-P002",
            holder_type="community",
            ring_tm3=[
                (136122.09, 1279348.11),
                (136122.2, 1279468.07),
                (136282.15, 1279467.93),
                (136282.04, 1279347.96),
            ],
        ),
        ParcelSettings(
            parcel_id="SYN-P003",
            holder_type="plantation lease",
            ring_tm3=[
                (136541.7, 1279067.81),
                (136541.84, 1279217.76),
                (137041.69, 1279217.31),
                (137041.55, 1279067.35),
            ],
        ),
        ParcelSettings(
            parcel_id="SYN-P004",
            holder_type="community",
            ring_tm3=[
                (137041.91, 1279467.23),
                (137042.05, 1279617.19),
                (137261.98, 1279616.99),
                (137261.85, 1279467.03),
            ],
        ),
        ParcelSettings(
            parcel_id="SYN-P005",
            holder_type="community",
            ring_tm3=[
                (135742.63, 1279818.31),
                (135742.77, 1279968.26),
                (135942.71, 1279968.08),
                (135942.57, 1279818.13),
            ],
        ),
        ParcelSettings(
            parcel_id="SYN-P006",
            holder_type="plantation lease",
            ring_tm3=[
                (137142.88, 1280566.81),
                (137143.07, 1280766.75),
                (137542.94, 1280766.38),
                (137542.76, 1280566.44),
            ],
        ),
    ]


class MapsSettings(_Model):
    """A3 layouts and the public data they use."""

    dpi: int = 200  # full-size PNG; the vector PDF is the primary output (ADR-0032)
    small_dpi: int = 50
    maps_dir: Path | None = None  # default: <outputs_dir>/maps
    figures_dir: Path | None = Path("docs/figures")  # small PNG and PDF copies; null to skip
    external_dir: Path = Path("data/external")
    download: bool = (
        True  # fetch missing public data (checksummed); false = never touch the network
    )


class FieldSettings(_Model):
    """Field mapping template, sample dataset and import limits (UC-7)."""

    field_dir: Path | None = None  # default: <outputs_dir>/field
    seed: int = 20260314
    survey_date: str = "2026-03-14"  # ISO date of the sample survey
    n_outcrop: int = 12
    n_rockchip: int = 10
    n_soil_rows: int = 4
    n_soil_cols: int = 5
    max_distance_m: float = 5000.0  # accepted distance of a record from the project centre


class SectionSettings(_Model):
    """A section line in plan: ``offset_m`` along the stock elongation (N315) from the centre."""

    section_id: str
    offset_m: float
    azimuth_deg: float = 45.0  # direction of the line, perpendicular to the elongation
    half_length_m: float = 600.0


class BlockLayerSettings(_Model):
    """Which block model products go into the project GeoPackage (kept small on purpose)."""

    min_cu_pct: float = 0.1
    stride: int = 2  # every n-th block along each axis: a 10 m model becomes a 20 m grid
    contour_levels_pct: tuple[float, ...] = (0.2, 0.3, 0.4)
    slice_interval_m: float = 100.0
    sections: list[SectionSettings] = [
        SectionSettings(section_id="SEC-A", offset_m=-150.0),
        SectionSettings(section_id="SEC-B", offset_m=0.0),
        SectionSettings(section_id="SEC-C", offset_m=150.0),
    ]


class MineGridExportSettings(_Model):
    """Mine-grid deliverables: the published definition, the constraint layers and the DTM
    (spec 005 B, ADR-0029)."""

    name: str = "Bukit Hijau mine grid (synthetic, fictional)"
    definition_dir: Path = Path("gis/mine_grid")  # committed: WKT2, PROJ pipeline, JSON
    tolerance_m: float = 1e-6  # read-back tolerance of the constraint layers (AC88)
    # spatial-plan codes of the river buffer: exported as its own layer here, and the zones the
    # pit-shell constraint ``river_buffer`` forbids (ADR-0027), so both read the same polygons
    river_buffer_codes: list[str] = ["PROT"]
    # ASCII grid of the DTM; null: the spacing of the model's ground (modelling.model.dtm_spacing_m),
    # so the exported grid shares its nodes
    dtm_spacing_m: float | None = None
    tin_spacing_m: float = 40.0  # decimated TIN: every n-th node of the grid
    dtm_margin_m: float = 100.0  # DTM extent beyond the permit, in the mine grid


class GisSettings(_Model):
    """Phase 4a settings; every field has a documented default."""

    crs: CrsSettings = Field(default_factory=CrsSettings)
    vertical: VerticalSettings = Field(default_factory=VerticalSettings)
    azimuth: AzimuthSettings = Field(default_factory=AzimuthSettings)
    overlays: OverlaySettings = Field(default_factory=OverlaySettings)
    surface: SurfaceSurveyConfig = Field(default_factory=SurfaceSurveyConfig)
    geodb: GeoDbSettings = Field(default_factory=GeoDbSettings)
    targeting: TargetingSettings = Field(default_factory=TargetingSettings)
    permit: PermitSettings = Field(default_factory=PermitSettings)
    maps: MapsSettings = Field(default_factory=MapsSettings)
    field: FieldSettings = Field(default_factory=FieldSettings)
    blocks: BlockLayerSettings = Field(default_factory=BlockLayerSettings)
    mine_grid: MineGridExportSettings = Field(default_factory=MineGridExportSettings)
