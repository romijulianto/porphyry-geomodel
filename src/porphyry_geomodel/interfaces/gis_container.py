"""Composition root of the Phase 4a use cases (GIS, database, standards, targeting, maps, field)."""

from datetime import date
from pathlib import Path

import numpy as np

from porphyry_geomodel.application.block_layers import (
    BlockLayerParams,
    BuildBlockLayers,
    SectionLine,
)
from porphyry_geomodel.application.build_permit import BuildPermit, Permit, permit_layers
from porphyry_geomodel.application.check_standards import CheckStandards
from porphyry_geomodel.application.crs_report import ReportCrsChain
from porphyry_geomodel.application.import_field_data import ImportFieldData
from porphyry_geomodel.application.publish_gis import BuildProjectLayers, PublishGis
from porphyry_geomodel.application.run_targeting import RunTargeting, TargetingParams
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.infrastructure.composite_store import CsvCompositeSource
from porphyry_geomodel.infrastructure.contours import ContourpyTracer
from porphyry_geomodel.infrastructure.crs_chain import LegacyDatumConfig, PyprojCrsChain
from porphyry_geomodel.infrastructure.csv_repository import (
    CsvDrillholeRepository,
    CuratedCsvRepository,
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
from porphyry_geomodel.infrastructure.geopackage import GeoPackagePublisher
from porphyry_geomodel.infrastructure.geopackage_inspector import PyogrioInspector
from porphyry_geomodel.infrastructure.interop.footprint import GeoJsonFootprintSource
from porphyry_geomodel.infrastructure.maps.figures import MapRenderer, load_map_data
from porphyry_geomodel.infrastructure.ofr_deposits import deposit_layer
from porphyry_geomodel.infrastructure.report_sink import DirectoryReportSink
from porphyry_geomodel.infrastructure.standards_repo import CodeListRepository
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


def build_transform(settings: Settings) -> MineGridTransform:
    """Mine grid <-> UTM similarity transform from the synthetic grid and the CRS settings."""
    g, c = settings.synth.mine_grid, settings.gis.crs
    return MineGridTransform(
        mine_e0=g.centre_e,
        mine_n0=g.centre_n,
        utm_e0=c.utm_e0,
        utm_n0=c.utm_n0,
        rotation_deg=g.rotation_deg_to_utm,
        rl_offset=g.rl_offset,
        scale=c.scale,
    )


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


def gis_dir(settings: Settings) -> Path:
    """Folder of the project GeoPackage, rasters and web exports."""
    return settings.paths.outputs_dir / "gis"


def gpkg_path(settings: Settings) -> Path:
    """The project GeoPackage (EPSG:32750 layers plus the regional EPSG:4326 layer)."""
    return gis_dir(settings) / settings.gis.geodb.gpkg_name


def build_surface_generator(settings: Settings) -> SurfaceSurveyGenerator:
    """Synthetic soil, rock-chip and magnetic surveys consistent with the deposit."""
    return SurfaceSurveyGenerator(settings.synth, settings.gis.surface)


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
    )


def block_model_exists(settings: Settings) -> bool:
    """True when the block model of the model step is on disk."""
    return (settings.paths.outputs_dir / "model" / "block_model.csv").exists()


def load_postgis(settings: Settings) -> dict[str, int]:
    """Create the schema and load the same layers into PostGIS (optional extra ``postgis``)."""
    import os

    from porphyry_geomodel.infrastructure.postgis import PostgisLoader

    env = settings.gis.geodb.postgis_dsn_env
    dsn = os.environ.get(env)
    if not dsn:
        raise SystemExit(f"environment variable {env} is not set (see docker/compose.postgis.yml)")
    layers, _ = build_layer_builder(settings).execute()
    loader = PostgisLoader(dsn)
    loader.reset()
    loader.create_schema()
    return loader.load(layers)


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
            mag_low_nt=t.mag_low_nt,
            mag_high_nt=t.mag_high_nt,
            contact_zero_m=t.contact_zero_m,
            structure_zero_m=t.structure_zero_m,
            threshold=t.threshold,
            min_area_ha=t.min_area_ha,
            max_targets=t.max_targets,
        ),
    )


def build_permit(settings: Settings) -> BuildPermit:
    """Permit use case: fictional polygon quoted to the arc-second, two area measures."""
    p = settings.gis.permit
    return BuildPermit(
        build_transform(settings),
        build_crs_chain(settings),
        PyprojGeodesicArea(),
        p.permit_id,
        p.vertices_mine,
    )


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
    if ofr.exists():
        layers.append(deposit_layer(ofr))
    else:
        notes.append("PorCuTX2008.txt missing: layer ref_porphyry_deposit_pt not published")
    publisher = build_publisher(settings)
    publisher.publish(layers)
    out_dir = settings.paths.outputs_dir / "permit"
    DirectoryReportSink(out_dir).write("permit_vertices.md", permit.vertex_table_markdown())
    transform, conv = build_transform(settings), build_crs_chain(settings)
    lon, lat = conv.utm_to_wgs84(np.array([transform.utm_e0]), np.array([transform.utm_n0]))
    data = load_map_data(
        publisher.path,
        gis_dir(settings) / "target_prospectivity.tif",
        countries,
        (float(lon[0]), float(lat[0])),
        transform.rotation_deg,
    )
    renderer = MapRenderer(conv, maps_dir(settings), m.figures_dir, m.dpi, m.small_dpi)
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
