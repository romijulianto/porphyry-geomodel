"""Composition root of the Phase 4a use cases (GIS, database, standards, targeting, maps, field)."""

from datetime import date
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.analyse_overlaps import (
    AnalyseOverlaps,
    OverlapReport,
    OverlayKind,
    OverlayZone,
    overlay_layers,
)
from porphyry_geomodel.application.block_layers import (
    BlockLayerParams,
    BuildBlockLayers,
    SectionLine,
)
from porphyry_geomodel.application.build_permit import BuildPermit, Permit, permit_layers
from porphyry_geomodel.application.check_standards import CheckStandards
from porphyry_geomodel.application.crs_report import ReportCrsChain
from porphyry_geomodel.application.geodesy_report import (
    DeclinationInput,
    GeodesyParams,
    ReportGeodesy,
)
from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.import_field_data import ImportFieldData
from porphyry_geomodel.application.publish_gis import BuildProjectLayers, PublishGis
from porphyry_geomodel.application.run_targeting import RunTargeting, TargetingParams
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.geodesy import from_dms
from porphyry_geomodel.domain.helmert import ControlPoint, HelmertFit, fit_helmert_2d
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.contours import ContourpyTracer
from porphyry_geomodel.infrastructure.crs_chain import LegacyDatumConfig, PyprojCrsChain
from porphyry_geomodel.infrastructure.csv_repository import (
    CsvDrillholeRepository,
    CuratedCsvRepository,
)
from porphyry_geomodel.infrastructure.curation_register import CsvCurationRegister
from porphyry_geomodel.infrastructure.datums import (
    HorizontalDatumSpec,
    LegacyDatumSpec,
    PyprojDatumCatalogue,
)
from porphyry_geomodel.infrastructure.estimation.stores import FileGradeBlockStore
from porphyry_geomodel.infrastructure.external_data import fetch_all
from porphyry_geomodel.infrastructure.field_gpkg import (
    FieldTemplateWriter,
    GeoPackageFieldSource,
    GeoPackageFieldStore,
    write_field_dataset,
)
from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
from porphyry_geomodel.infrastructure.geoid import ProjGeoid
from porphyry_geomodel.infrastructure.geopackage import GeoPackagePublisher
from porphyry_geomodel.infrastructure.geopackage_inspector import PyogrioInspector
from porphyry_geomodel.infrastructure.grid_geometry import PyprojGridGeometry
from porphyry_geomodel.infrastructure.interop.footprint import GeoJsonFootprintSource
from porphyry_geomodel.infrastructure.mag_grid import grid_magnetics
from porphyry_geomodel.infrastructure.maps.figures import MapRenderer, load_map_data
from porphyry_geomodel.infrastructure.maps.sheet import OrientationNote
from porphyry_geomodel.infrastructure.ofr_deposits import deposit_layer
from porphyry_geomodel.infrastructure.overlay_measure import (
    ParcelReprojector,
    ShapelyOverlayMeasure,
)
from porphyry_geomodel.infrastructure.raster import Grid
from porphyry_geomodel.infrastructure.report_sink import DirectoryReportSink
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
from porphyry_geomodel.infrastructure.stock_surface import NpzStockSurface
from porphyry_geomodel.infrastructure.surface_store import SurfaceCsvStore
from porphyry_geomodel.infrastructure.synthetic.field_sample import (
    FieldSampleConfig,
    FieldSampleGenerator,
)
from porphyry_geomodel.infrastructure.synthetic.surface import SurfaceSurveyGenerator
from porphyry_geomodel.infrastructure.targeting_io import (
    ProjectEvidenceSource,
    ScipyGridder,
    TargetOutputWriter,
    TruthFootprint,
)
from porphyry_geomodel.interfaces.geomodel_container import curated_dir
from porphyry_geomodel.interfaces.settings import Settings


def build_fit(settings: Settings) -> HelmertFit:
    """Least-squares 2D Helmert of the mine grid from the surveyed control points."""
    return fit_helmert_2d(
        [
            ControlPoint(p.point_id, p.mine_x, p.mine_y, p.utm_e, p.utm_n)
            for p in settings.gis.crs.control_points
        ]
    )


def build_transform(settings: Settings) -> MineGridTransform:
    """Mine grid <-> UTM similarity transform: the fitted result, anchored at the deposit centre."""
    g = settings.synth.mine_grid
    return build_fit(settings).to_transform(g.centre_e, g.centre_n, g.rl_offset)


def build_crs_chain(settings: Settings) -> PyprojCrsChain:
    """pyproj adapter with the configured legacy datum operation."""
    c = settings.gis.crs
    return PyprojCrsChain(
        c.utm_epsg,
        LegacyDatumConfig(
            geographic_epsg=c.legacy_geographic_epsg,
            projected_epsg=c.legacy_projected_epsg,
            operation_name=c.legacy_operation_name,
        ),
    )


def build_datum_catalogue(settings: Settings) -> PyprojDatumCatalogue:
    """SRGI2013 identities, the WGS 84 difference and the legacy datums of the configuration."""
    c = settings.gis.crs
    return PyprojDatumCatalogue(
        HorizontalDatumSpec(
            projected_epsg=c.utm_epsg,
            geographic_2d_epsg=c.geographic_2d_epsg,
            geographic_3d_epsg=c.geographic_3d_epsg,
            geocentric_epsg=c.geocentric_epsg,
            compound_epsg=c.compound_epsg,
        ),
        tuple(
            LegacyDatumSpec(d.key, d.role, d.geographic_epsg, d.projected_epsg, d.caveat)
            for d in c.legacy_datums
        ),
    )


def build_geoid(settings: Settings) -> ProjGeoid:
    """EGM2008 geoid through PROJ from the committed grid crop."""
    v = settings.gis.vertical
    return ProjGeoid(v.grid_dir, v.vertical_epsg)


def curated_source(settings: Settings) -> CuratedCsvRepository:
    """The curated drillhole tables written by ``pgm curate``: what the project database holds."""
    return CuratedCsvRepository(curated_dir(settings))


def build_crs_report(settings: Settings) -> ReportCrsChain:
    """CRS verification use case on the curated collars; writes ``outputs/crs/crs_report.md``."""
    return ReportCrsChain(
        curated_source(settings),
        build_transform(settings),
        build_crs_chain(settings),
        DirectoryReportSink(settings.paths.outputs_dir / "crs"),
        settings.gis.crs.n_legacy_collars,
    )


def build_geodesy_report(settings: Settings) -> ReportGeodesy:
    """Geodesy use case on the curated collars; writes ``outputs/crs/geodesy_report.md``."""
    a, c, g = settings.gis.azimuth, settings.gis.crs, settings.synth.mine_grid
    return ReportGeodesy(
        curated_source(settings),
        build_fit(settings),
        build_transform(settings),
        build_crs_chain(settings),
        PyprojGridGeometry(c.utm_epsg),
        build_geoid(settings),
        build_datum_catalogue(settings),
        DeclinationInput(
            declination_deg=a.declination_deg,
            uncertainty_deg=a.declination_uncertainty_deg,
            secular_variation_deg_per_yr=a.secular_variation_deg_per_yr,
            date=a.date,
            model=a.model,
            source=a.source,
            verified=a.verified,
            inclination_deg=a.inclination_deg,
            inclination_note=a.inclination_note,
        ),
        GeodesyParams(
            observation_epoch=c.observation_epoch,
            plate_rate_m_per_yr=c.plate_rate_m_per_yr,
            rl_offset=g.rl_offset,
            national_geoid_model=settings.gis.vertical.national_model,
            national_geoid_status=settings.gis.vertical.national_model_status,
            example_reading_deg=a.example_reading_deg,
        ),
        DirectoryReportSink(settings.paths.outputs_dir / "crs"),
    )


def gis_dir(settings: Settings) -> Path:
    """Folder of the project GeoPackage, rasters and web exports."""
    return settings.paths.outputs_dir / "gis"


def gpkg_path(settings: Settings) -> Path:
    """The project GeoPackage (EPSG:9490 layers plus the regional EPSG:4326 layer)."""
    return gis_dir(settings) / settings.gis.geodb.gpkg_name


def build_surface_generator(settings: Settings) -> SurfaceSurveyGenerator:
    """Synthetic soil, rock-chip and magnetic surveys consistent with the deposit."""
    return SurfaceSurveyGenerator(settings.synth, settings.gis.surface)


def mag_continuation_m(settings: Settings) -> float:
    """Upward continuation before the magnetic derivatives: half a line spacing."""
    return 0.5 * settings.gis.surface.mag.line_spacing


def grid_survey_magnetics(settings: Settings) -> Grid:
    """Grid the stored magnetic readings and write the TMI, analytic-signal and tilt rasters."""
    return grid_magnetics(
        build_surface_store(settings).magnetics(),
        build_transform(settings),
        settings.gis.crs.utm_epsg,
        settings.gis.surface.mag.grid_cell_m,
        gis_dir(settings) / "geophys_mag_tmi.tif",
        mag_continuation_m(settings),
    )


def build_surface_store(settings: Settings) -> SurfaceCsvStore:
    """CSV storage of the surface surveys below ``processed_dir/surface``."""
    return SurfaceCsvStore(settings.paths.processed_dir / "surface")


def build_publisher(settings: Settings) -> GeoPackagePublisher:
    """GeoPackage publisher for the project file."""
    created = settings.gis.geodb.created
    return GeoPackagePublisher(
        gpkg_path(settings), date.fromisoformat(created) if created else None
    )


def build_layer_builder(settings: Settings) -> BuildProjectLayers:
    """Assembles the curated drillhole, geochemistry and geophysics layers."""
    return BuildProjectLayers(
        curated_source(settings),
        CsvCompositeSource(settings.paths.processed_dir),
        build_surface_store(settings),
        build_transform(settings),
        settings.gis.crs.utm_epsg,
        settings.gis.geodb.trace_step_m,
        settings.detection_limits(),
        register=CsvCurationRegister(
            curated_dir(settings), settings.paths.outputs_dir / "curation"
        ),
    )


def build_publish_gis(settings: Settings) -> PublishGis:
    """Publish use case: layers to the project GeoPackage."""
    return PublishGis(build_layer_builder(settings), build_publisher(settings))


def build_block_layers(settings: Settings) -> BuildBlockLayers:
    """Block model, grade contour, section and imported-footprint layers (need the model steps)."""
    b = settings.gis.blocks
    out = settings.paths.outputs_dir
    c = settings.synth.mine_grid
    strike = np.radians(315.0)  # the stock elongation, as in estimation
    sections = []
    for s in b.sections:
        mid = np.array(
            [c.centre_e + s.offset_m * np.sin(strike), c.centre_n + s.offset_m * np.cos(strike)]
        )
        az = np.radians(s.azimuth_deg)
        half = s.half_length_m * np.array([np.sin(az), np.cos(az)])
        start, end = mid - half, mid + half
        sections.append(
            SectionLine(
                s.section_id, (float(start[0]), float(start[1])), (float(end[0]), float(end[1]))
            )
        )
    return BuildBlockLayers(
        FileGradeBlockStore(out / "model"),
        ContourpyTracer(),
        GeoJsonFootprintSource(
            out / "interop" / "footprints", settings.modelling.interop.footprint_surface
        ),
        build_transform(settings),
        settings.gis.crs.utm_epsg,
        BlockLayerParams(b.min_cu_pct, b.stride, b.contour_levels_pct, b.slice_interval_m),
        sections,
        NpzStockSurface(out / "model", settings.modelling.interop.footprint_surface),
    )


def block_model_exists(settings: Settings) -> bool:
    """True when the block model of the model step is on disk."""
    return (settings.paths.outputs_dir / "model" / "block_model.csv").exists()


def collect_layers(settings: Settings) -> list[LayerData]:
    """Every layer the project holds: drillholes, QC and register, surface data, permit, overlays
    and, when the model step has run, the block, contour and stock-surface layers."""
    utm = settings.gis.crs.utm_epsg
    layers, _ = build_layer_builder(settings).execute(build_crs_report(settings).execute())
    permit = build_permit(settings).execute()
    layers += permit_layers(permit, utm)
    zones, overlaps = analyse_overlaps(settings, permit)
    measure = ShapelyOverlayMeasure(build_crs_chain(settings), PyprojGeodesicArea())
    layers += overlay_layers(zones, overlaps, measure, utm)
    if block_model_exists(settings):
        layers += build_block_layers(settings).execute()
    return layers


def load_postgis(settings: Settings) -> tuple[dict[str, int], dict[str, str]]:
    """Create the schema and load every layer into PostGIS (optional extra ``postgis``).

    Returns the row count per loaded table and the layers left out on purpose, with the reason.
    A layer that is neither loaded nor on the skip list raises ``UnknownLayerError``.
    """
    import os

    from porphyry_geomodel.infrastructure.postgis import PostgisLoader

    env = settings.gis.geodb.postgis_dsn_env
    dsn = os.environ.get(env)
    if not dsn:
        raise SystemExit(f"environment variable {env} is not set (see docker/compose.postgis.yml)")
    layers = collect_layers(settings)
    loader = PostgisLoader(dsn)
    loader.reset()
    loader.create_schema()
    counts = loader.load(layers)
    return counts, loader.skipped


def build_standards_check() -> CheckStandards:
    """Standards check use case with the packaged code lists."""
    return CheckStandards(PyogrioInspector(), CodeListRepository().load())


def build_targeting(settings: Settings) -> RunTargeting:
    """Targeting use case: evidence from the project files, truth only for validation."""
    t, root = settings.gis.targeting, settings.paths
    transform = build_transform(settings)
    return RunTargeting(
        ProjectEvidenceSource(
            gis_dir(settings) / "geophys_mag_tmi.tif",
            gis_dir(settings) / "geophys_mag_as.tif",
            build_surface_store(settings),
            CsvDrillholeRepository(root.raw_dir),
            transform,
            settings.synth.dyke,
            settings.gis.crs.utm_epsg,
        ),
        ScipyGridder(),
        TruthFootprint(
            root.truth_dir / "true_field.npz",
            transform,
            settings.synth.stock.apex_rl,
            t.truth_window_m,
            t.truth_cu_threshold_pct,
        ),
        TargetOutputWriter(
            gis_dir(settings), root.outputs_dir / "targets", build_publisher(settings)
        ),
        TargetingParams(
            weights=dict(t.weights),
            gamma=t.gamma,
            geochem_z_low=t.geochem_z_low,
            geochem_z_high=t.geochem_z_high,
            magnetic_evidence=t.magnetic_evidence,
            mag_low_nt=t.mag_low_nt,
            mag_high_nt=t.mag_high_nt,
            as_low_nt_m=t.as_low_nt_m,
            as_high_nt_m=t.as_high_nt_m,
            cv_block_m=t.cv_block_m,
            cv_folds=t.cv_folds,
            cv_buffer_blocks=t.cv_buffer_blocks,
            cv_seed=t.cv_seed,
            contact_zero_m=t.contact_zero_m,
            structure_zero_m=t.structure_zero_m,
            threshold=t.threshold,
            min_area_ha=t.min_area_ha,
            max_targets=t.max_targets,
        ),
    )


def build_permit(settings: Settings) -> BuildPermit:
    """Permit use case: rectilinear WIUP-style polygon on SRGI2013, two area measures."""
    p = settings.gis.permit
    corners = [(from_dms(lon), from_dms(lat)) for lon, lat in p.vertices_dms]
    return BuildPermit(
        build_crs_chain(settings), PyprojGeodesicArea(), p.permit_id, corners, p.densify_m
    )


TOPOGRAPHY_NOTE = (
    "synthetic terrain model of the generator, heights relative to EGM2008 (no real DEM). "
    "A real sheet cites its DEM (for example DEMNAS or SRTM), vertical datum and date (verify)."
)


def build_overlay_zones(settings: Settings) -> list[OverlayZone]:
    """The synthetic overlays as zones on the project UTM grid (parcels reprojected from TM-3)."""
    o, t = settings.gis.overlays, build_transform(settings)

    def shifted(ring: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        return tuple((t.utm_e0 + de, t.utm_n0 + dn) for de, dn in ring)

    zones: list[OverlayZone] = []
    for kind, items in (
        (OverlayKind.FOREST, o.forest),
        (OverlayKind.SPATIAL_PLAN, o.spatial_plan),
        (OverlayKind.NEIGHBOUR, o.neighbour),
    ):
        zones += [
            OverlayZone(
                kind,
                z.zone_id,
                z.code,
                z.name,
                shifted(z.ring),
                {"ppkh_status": z.ppkh_status} if z.ppkh_status else {},
            )
            for z in items
        ]
    reproject = ParcelReprojector(o.parcel_epsg, settings.gis.crs.utm_epsg)
    for parcel in o.parcels:
        holder = parcel.holder_type.upper().replace(" ", "_")
        zones.append(
            OverlayZone(
                OverlayKind.PARCEL,
                parcel.parcel_id,
                holder,
                f"Parcel {parcel.parcel_id} ({parcel.holder_type}, synthetic)",
                reproject.ring_to_utm(parcel.ring_tm3),
                {"holder_type": holder, "source_epsg": str(o.parcel_epsg)},
            )
        )
    return zones


def analyse_overlaps(settings: Settings, permit: Permit) -> tuple[list[OverlayZone], OverlapReport]:
    """Overlay zones and the overlap of the permit with them, hectares per class."""
    zones = build_overlay_zones(settings)
    measure = ShapelyOverlayMeasure(build_crs_chain(settings), PyprojGeodesicArea())
    return zones, AnalyseOverlaps(measure).execute(permit.outline_utm, zones)


def maps_dir(settings: Settings) -> Path:
    """Folder of the PDF and PNG maps."""
    return settings.gis.maps.maps_dir or settings.paths.outputs_dir / "maps"


def fetch_external_data(settings: Settings) -> list[tuple[str, bool]]:
    """Download (or confirm) the checksummed public files and refresh ``SOURCES.md``."""
    return fetch_all(settings.gis.maps.external_dir)


def render_maps(settings: Settings) -> tuple[Permit, list[Path], list[str]]:
    """Publish permit and regional layers, then draw the three A3 sheets.

    Returns the permit, the written files and notes (for example a skipped download).
    """
    m, notes = settings.gis.maps, []
    ext = m.external_dir
    if m.download:
        try:
            fetch_external_data(settings)
        except (ConnectionError, OSError) as exc:
            notes.append(
                f"public data not downloaded ({exc}); maps drawn without the missing parts"
            )
    ofr = ext / "PorCuTX2008.txt"
    countries = ext / "ne_50m_admin_0_countries.zip"
    permit = build_permit(settings).execute()
    layers = permit_layers(permit, settings.gis.crs.utm_epsg)
    zones, overlaps = analyse_overlaps(settings, permit)
    measure = ShapelyOverlayMeasure(build_crs_chain(settings), PyprojGeodesicArea())
    layers += overlay_layers(zones, overlaps, measure, settings.gis.crs.utm_epsg)
    if ofr.exists():
        layers.append(deposit_layer(ofr))
    else:
        notes.append("PorCuTX2008.txt missing: layer ref_porphyry_deposit_pt not published")
    publisher = build_publisher(settings)
    publisher.publish(layers)
    out_dir = settings.paths.outputs_dir / "permit"
    sink = DirectoryReportSink(out_dir)
    sink.write("permit_vertices.md", permit.vertex_table_markdown())
    sink.write("permit_overlaps.md", overlaps.to_markdown())
    transform, conv = build_transform(settings), build_crs_chain(settings)
    lon, lat = conv.utm_to_geographic(np.array([transform.utm_e0]), np.array([transform.utm_n0]))
    data = load_map_data(
        publisher.path,
        gis_dir(settings) / "target_prospectivity.tif",
        countries,
        (float(lon[0]), float(lat[0])),
        transform.rotation_deg,
    )
    factors = PyprojGridGeometry(settings.gis.crs.utm_epsg).factors(float(lon[0]), float(lat[0]))
    a = settings.gis.azimuth
    orientation = OrientationNote(
        declination_deg=a.declination_deg,
        convergence_deg=factors.convergence_deg,
        mine_rotation_deg=transform.rotation_deg,
        date=a.date,
        model=a.model if a.verified else f"{a.model}, illustrative",
        topography=TOPOGRAPHY_NOTE,
    )
    renderer = MapRenderer(
        conv,
        maps_dir(settings),
        m.figures_dir,
        m.dpi,
        m.small_dpi,
        orientation=orientation,
        overlap_text=overlaps.to_text(),
    )
    return permit, renderer.render_all(data, permit), notes


def field_dir(settings: Settings) -> Path:
    """Folder of the field template, the sample dataset and the import reports."""
    return settings.gis.field.field_dir or settings.paths.outputs_dir / "field"


def template_path(settings: Settings) -> Path:
    """The empty field mapping template (QField / QGIS)."""
    return field_dir(settings) / "field_mapping_template.gpkg"


def sample_path(settings: Settings) -> Path:
    """The sample field dataset as returned from the field (with invalid records)."""
    return field_dir(settings) / "field_survey_sample.gpkg"


def build_field_template(settings: Settings) -> tuple[Path, int]:
    """Write the template; returns its path and the number of constraint triggers."""
    created = settings.gis.geodb.created
    writer = FieldTemplateWriter(
        CodeListRepository().load(), date.fromisoformat(created) if created else None
    )
    path = template_path(settings)
    return path, writer.write(path)


def write_field_sample(settings: Settings) -> tuple[Path, dict[str, int]]:
    """Generate the sample dataset (valid and deliberately invalid records)."""
    f = settings.gis.field
    config = FieldSampleConfig(
        f.seed,
        date.fromisoformat(f.survey_date),
        f.n_outcrop,
        f.n_rockchip,
        f.n_soil_rows,
        f.n_soil_cols,
    )
    records = FieldSampleGenerator(config, build_transform(settings), build_crs_chain(settings))
    path = sample_path(settings)
    return path, write_field_dataset(path, records.generate())


def build_import_field(settings: Settings) -> ImportFieldData:
    """Import use case: validate returned field data and append it to the project GeoPackage."""
    transform = build_transform(settings)
    return ImportFieldData(
        GeoPackageFieldSource(),
        GeoPackageFieldStore(gpkg_path(settings)),
        build_publisher(settings),
        build_crs_chain(settings),
        CodeListRepository().load(),
        DirectoryReportSink(field_dir(settings)),
        (transform.utm_e0, transform.utm_n0),
        settings.gis.field.max_distance_m,
    )
