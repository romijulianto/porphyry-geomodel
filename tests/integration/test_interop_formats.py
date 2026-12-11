"""AC20: every exchange format round-trips geometry within 1e-6 m (tiny inputs, no GemPy)."""

import json
from pathlib import Path

import numpy as np
import pytest

from porphyry_geomodel.application.export_interop import (
    TOLERANCE_M,
    ExportInterop,
    ImportSurface,
    geometry_error,
)
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.desurvey import desurvey
from porphyry_geomodel.domain.interchange import InteropBundle, sample_trace
from porphyry_geomodel.domain.mesh import SurfaceMesh, grid_mesh
from porphyry_geomodel.infrastructure.interop.block_csv import BlockCsvExporter, read_block_csv
from porphyry_geomodel.infrastructure.interop.drillhole_csv import PROFILES, DrillholeCsvExporter
from porphyry_geomodel.infrastructure.interop.dxf import DxfExporter, audit_dxf
from porphyry_geomodel.infrastructure.interop.footprint import (
    GeoJsonFootprintStore,
    ShapelyFootprintBuilder,
)
from porphyry_geomodel.infrastructure.interop.independent_checks import (
    ogr_read_dxf,
    omf_validate_file,
)
from porphyry_geomodel.infrastructure.interop.omf_format import OmfExporter
from porphyry_geomodel.infrastructure.interop.report import MarkdownInteropReport
from porphyry_geomodel.infrastructure.interop.surpac import SurpacExporter, read_str, read_triangles
from porphyry_geomodel.infrastructure.interop.tsurf import TSurfExporter, read_tsurf, write_tsurf
from tests.unit.application.fakes import clean_database


def _bundle() -> InteropBundle:
    db = clean_database(4)
    holes, _ = db.build_drillholes()
    traces = tuple(
        sample_trace(
            h.collar.hole_id,
            desurvey(
                (h.collar.x, h.collar.y, h.collar.z),
                [s.depth for s in db.surveys if s.hole_id == h.collar.hole_id],
                [s.azimuth for s in db.surveys if s.hole_id == h.collar.hole_id],
                [s.dip for s in db.surveys if s.hole_id == h.collar.hole_id],
            ),
            h.collar.max_depth,
            7.5,
        )
        for h in holes
    )
    rng = np.random.default_rng(3)
    xs, ys = np.linspace(0.0, 90.0, 7), np.linspace(0.0, 60.0, 5)
    dome = grid_mesh("stock_contact", xs, ys, 1300.0 + rng.normal(0.0, 7.3, (5, 7)) + 1 / 3)
    plane = grid_mesh("dyke_wall_lower", xs, ys, np.full((5, 7), 1350.123456789))
    d = BlockModelDefinition(-20.0, -20.0, 1280.0, 10.0, 10.0, 10.0, 4, 3, 2)
    lith = rng.integers(0, 4, d.n_blocks).astype(np.int8)
    weath = rng.integers(0, 4, d.n_blocks).astype(np.int8)
    lith[:3], weath[:3] = -1, -1
    return InteropBundle(db, traces, (dome, plane), BlockModel(d, lith, weath))


@pytest.mark.parametrize("name", sorted(PROFILES))
def test_drillhole_csv_sets_round_trip_every_table(tmp_path: Path, name: str) -> None:
    bundle = _bundle()
    exporter = DrillholeCsvExporter(PROFILES[name])
    files = exporter.export(bundle, tmp_path)
    assert [f.name for f in files] == ["collar.csv", "survey.csv", "assay.csv", "lithology.csv"]
    back = exporter.read_back(tmp_path)
    assert geometry_error(bundle, back)[0] <= TOLERANCE_M
    assert len(back.database.assays) == len(bundle.database.assays)
    assert [i.lith_code for i in back.database.lithologies] == [
        i.lith_code for i in bundle.database.lithologies
    ]
    assert back.database.assays[0].cu_pct == pytest.approx(bundle.database.assays[0].cu_pct)


def test_package_headers_follow_the_documented_conventions(tmp_path: Path) -> None:
    bundle = _bundle()
    first_lines = {}
    for name, profile in PROFILES.items():
        DrillholeCsvExporter(profile).export(bundle, tmp_path)
        first_lines[name] = (
            (tmp_path / name / "collar.csv").read_text(encoding="utf-8").splitlines()
        )
    assert first_lines["leapfrog"][0] == "Hole ID,Easting,Northing,Elevation,Max Depth"
    assert first_lines["micromine"][0] == "HOLEID,EAST,NORTH,RL,DEPTH"
    assert first_lines["datamine"][0] == "BHID,XCOLLAR,YCOLLAR,ZCOLLAR,DEPTH"
    assert first_lines["surpac"][0] == "hole_id,y,x,z,max_depth"
    # Surpac writes northing before easting: H01 sits at x=80, y=0
    x_first = first_lines["leapfrog"][2].split(",")
    y_first = first_lines["surpac"][2].split(",")
    assert (x_first[1], x_first[2]) == (y_first[2], y_first[1])


def _survey_dips(tmp_path: Path, name: str) -> list[float]:
    path = tmp_path / name / "survey.csv"
    lines = path.read_text(encoding="utf-8").splitlines()[1:]
    return [float(line.split(",")[3]) for line in lines]


def test_datamine_survey_writes_positive_dip_downward_and_the_others_negative(
    tmp_path: Path,
) -> None:
    """AC79: DESURV/HOLES3D DIPMETH defaults to 1, positive dip points down (vendor help, read
    2026-12-11); Micromine documents negative inclination as down holes. The source is negative."""
    bundle = _bundle()
    source = [s.dip for s in bundle.database.surveys]
    assert max(source) < 0  # every synthetic hole points down
    for profile in PROFILES.values():
        DrillholeCsvExporter(profile).export(bundle, tmp_path)
    assert _survey_dips(tmp_path, "datamine") == pytest.approx([-d for d in source], abs=1e-6)
    for name in ("leapfrog", "micromine", "surpac"):
        assert _survey_dips(tmp_path, name) == pytest.approx(source, abs=1e-6)


def test_every_profile_states_what_is_verified_and_from_which_source() -> None:
    """AC79: a convention is either confirmed with a vendor URL and a date, or says unverified."""
    for name, profile in PROFILES.items():
        assert profile.dip_status in {"confirmed", "unverified"}, name
        if profile.dip_status == "confirmed":
            assert profile.dip_source.startswith("https://"), name
            assert profile.dip_read_on == "2026-12-11" or name == "leapfrog", name
        else:
            assert profile.dip_source == "", name
    assert PROFILES["surpac"].dip_status == "unverified"


def test_the_distinct_format_count_is_derived_from_the_registered_exporters() -> None:
    """AC79: six distinct formats plus four header profiles of one of them, counted in code."""
    from porphyry_geomodel.infrastructure.interop import (
        DISTINCT_FORMATS,
        DRILLHOLE_CSV_PROFILES,
        distinct_format_names,
    )

    exporters = [
        *(DrillholeCsvExporter(p) for p in PROFILES.values()),
        OmfExporter(),
        DxfExporter(),
        TSurfExporter(),
        SurpacExporter(),
        BlockCsvExporter(),
    ]
    names = distinct_format_names(e.format_name for e in exporters)
    assert names == DISTINCT_FORMATS
    assert len(DISTINCT_FORMATS) == 6
    assert DRILLHOLE_CSV_PROFILES == len(PROFILES) == 4


def test_format_summary_counts_formats_not_exporters() -> None:
    from porphyry_geomodel.infrastructure.interop import format_summary

    names = ["csv-leapfrog", "csv-micromine", "csv-datamine", "csv-surpac", "omf", "dxf"]
    assert format_summary(names) == "3 distinct formats plus 4 drillhole CSV header profiles"


def test_tsurf_round_trip(tmp_path: Path) -> None:
    bundle = _bundle()
    exporter = TSurfExporter()
    files = exporter.export(bundle, tmp_path)
    assert len(files) == 2
    back = exporter.read_back(tmp_path)
    assert geometry_error(bundle, back)[0] <= TOLERANCE_M
    text = (tmp_path / "stock_contact.ts").read_text(encoding="utf-8")
    assert text.startswith("GOCAD TSurf 1")
    assert "TFACE" in text
    assert text.rstrip().endswith("END")
    mesh = read_tsurf(tmp_path / "stock_contact.ts")
    assert mesh.name == "stock_contact"
    assert mesh.n_faces == bundle.surfaces[0].n_faces


def test_tsurf_reader_accepts_pvrtx_and_sparse_ids(tmp_path: Path) -> None:
    path = tmp_path / "t.ts"
    path.write_text(
        "GOCAD TSurf 1\nHEADER {\nname: tri\n}\nTFACE\nPVRTX 10 0 0 0 1.5\nPVRTX 20 1 0 0 1.5\n"
        "PVRTX 30 0 1 0 1.5\nTRGL 10 20 30\nEND\n",
        encoding="utf-8",
    )
    mesh = read_tsurf(path)
    assert mesh.name == "tri"
    assert mesh.faces.tolist() == [[0, 1, 2]]
    assert mesh.vertices[1].tolist() == [1.0, 0.0, 0.0]


def test_dxf_round_trip_and_ezdxf_audit(tmp_path: Path) -> None:
    bundle = _bundle()
    exporter = DxfExporter()
    files = exporter.export(bundle, tmp_path)
    assert audit_dxf(files[0]) == []
    back = exporter.read_back(tmp_path)
    assert geometry_error(bundle, back)[0] <= TOLERANCE_M
    assert {s.name for s in back.surfaces} == {"stock_contact", "dyke_wall_lower"}
    assert exporter.read_surface(files[0]).n_faces > 0


def test_dxf_without_surfaces_has_nothing_to_import(tmp_path: Path) -> None:
    bundle = InteropBundle(_bundle().database, _bundle().traces)
    path = DxfExporter().export(bundle, tmp_path)[0]
    with pytest.raises(ValueError, match="no 3DFACE"):
        DxfExporter().read_surface(path)


def test_omf_round_trip_including_the_block_model(tmp_path: Path) -> None:
    pytest.importorskip("omf")
    bundle = _bundle()
    exporter = OmfExporter()
    files = exporter.export(bundle, tmp_path)
    assert files[0].suffix == ".omf"
    back = exporter.read_back(tmp_path)
    error, compared = geometry_error(bundle, back)
    assert error <= TOLERANCE_M
    assert compared == ["traces", "surfaces", "block model"]
    assert back.blocks is not None
    assert np.array_equal(back.blocks.lithology, bundle.blocks.lithology)  # type: ignore[union-attr]


def test_surpac_style_str_and_project_triangle_table_round_trip(tmp_path: Path) -> None:
    bundle = _bundle()
    exporter = SurpacExporter()
    files = exporter.export(bundle, tmp_path)
    # the .dtm extension is not used: its text layout is not confirmed by an official source
    assert {f.suffix for f in files} == {".str", ".tri"}
    assert not list(tmp_path.glob("*.dtm"))
    back = exporter.read_back(tmp_path)
    assert geometry_error(bundle, back)[0] <= TOLERANCE_M
    strings = read_str(tmp_path / "drillhole_traces.str")
    assert len(strings) == 4
    # Surpac orders Y before X: the first record of H00 reads "<n>, Y, X, Z"
    first = (tmp_path / "drillhole_traces.str").read_text(encoding="utf-8").splitlines()
    assert first[1].startswith("0, 0.000")
    assert first[-1] == "0, 0.000, 0.000, 0.000, END"
    mesh = read_triangles(tmp_path / "stock_contact.tri")
    assert mesh.n_faces == bundle.surfaces[0].n_faces


def test_block_csv_round_trip_and_layout(tmp_path: Path) -> None:
    bundle = _bundle()
    exporter = BlockCsvExporter()
    files = exporter.export(bundle, tmp_path)
    header = files[0].read_text(encoding="utf-8").splitlines()[0]
    assert header == "xc,yc,zc,dx,dy,dz,lith,weath,lith_code,weath_code,domain_code"
    back = exporter.read_back(tmp_path)
    assert geometry_error(bundle, back)[0] <= TOLERANCE_M
    assert read_block_csv(files[0]).in_ground.sum() == bundle.blocks.in_ground.sum()  # type: ignore[union-attr]
    assert exporter.export(InteropBundle(bundle.database), tmp_path / "none") == []


def test_every_format_through_the_use_case_and_report(tmp_path: Path) -> None:
    exporters = [
        *(DrillholeCsvExporter(p) for p in PROFILES.values()),
        OmfExporter(),
        DxfExporter(),
        TSurfExporter(),
        SurpacExporter(),
        BlockCsvExporter(),
    ]
    results = ExportInterop(exporters, tmp_path, MarkdownInteropReport(tmp_path)).execute(_bundle())
    assert len(results) == 9
    assert all(r.passed for r in results), [(r.format_name, r.max_error_m) for r in results]
    report = (tmp_path / "interop_report.md").read_text(encoding="utf-8")
    assert "gocad-tsurf" in report
    assert "FAIL" not in report
    assert all(
        r["passed"] for r in json.loads((tmp_path / "interop_report.json").read_text("utf-8"))
    )


def _cone(name: str = "cone") -> SurfaceMesh:
    """A square pyramid: apex at 100 m above a 100 x 100 m base at z = 0 (mine-grid coordinates)."""
    base = np.array([[0.0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0], [50, 50, 100]])
    faces = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])
    return SurfaceMesh(name, base, faces)


def test_footprint_and_contours_of_an_imported_surface(tmp_path: Path) -> None:
    write_tsurf(_cone(), tmp_path / "cone.ts")
    footprint, path = ImportSurface(
        TSurfExporter(), ShapelyFootprintBuilder(), GeoJsonFootprintStore(tmp_path / "gis"), 25.0
    ).execute(tmp_path / "cone.ts")
    assert footprint.area_m2 == pytest.approx(10_000.0)
    assert [lvl for lvl, _ in footprint.contours] == [25.0, 50.0, 75.0]
    # the contour at 50 m is the square of half the base: perimeter 4 * 50
    ring = footprint.contours[1][1][0]
    assert np.abs(np.diff(ring, axis=0)).sum() == pytest.approx(200.0)
    poly = json.loads(path.read_text(encoding="utf-8"))
    assert poly["features"][0]["geometry"]["type"] == "Polygon"
    assert poly["features"][0]["properties"]["area_m2"] == 10000.0
    lines = json.loads((tmp_path / "gis" / "cone_contours.geojson").read_text(encoding="utf-8"))
    assert {f["properties"]["elevation_rl"] for f in lines["features"]} == {25.0, 50.0, 75.0}
    assert "mine grid" in lines["crs"]["properties"]["name"]


def test_footprint_from_a_dxf_surface_too(tmp_path: Path) -> None:
    bundle = InteropBundle(_bundle().database, (), (_cone(),))
    path = DxfExporter().export(bundle, tmp_path)[0]
    footprint, _ = ImportSurface(
        DxfExporter(), ShapelyFootprintBuilder(), GeoJsonFootprintStore(tmp_path / "gis"), 50.0
    ).execute(path)
    assert footprint.area_m2 == pytest.approx(10_000.0)
    assert [lvl for lvl, _ in footprint.contours] == [50.0]


def test_dxf_is_read_by_gdal_ogr_and_audited_by_ezdxf(tmp_path: Path) -> None:
    """Independent readers: the ezdxf auditor and GDAL/OGR see every trace and triangle."""
    bundle = _bundle()
    [path] = DxfExporter().export(bundle, tmp_path)
    assert audit_dxf(path) == []
    seen = ogr_read_dxf(path)
    assert seen.n_lines == len(bundle.traces)
    assert seen.n_polygons == sum(s.n_faces for s in bundle.surfaces)
    assert seen.has_z
    assert set(seen.layers) == {"DH_TRACES", "SURF_stock_contact", "SURF_dyke_wall_lower"}


def test_omf_file_is_valid_when_read_back_by_the_omf_package(tmp_path: Path) -> None:
    [path] = OmfExporter().export(_bundle(), tmp_path)
    assert omf_validate_file(path) == []
    broken = tmp_path / "broken.omf"
    broken.write_bytes(path.read_bytes()[:200])
    assert omf_validate_file(broken) != []


def test_block_csv_sidecar_carries_the_grid_definition_and_code_tables(tmp_path: Path) -> None:
    bundle = _bundle()
    csv, sidecar = BlockCsvExporter().export(bundle, tmp_path)
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    d = bundle.blocks.definition  # type: ignore[union-attr]
    assert meta["file"] == csv.name
    assert meta["origin_xyz_lower_corner"] == [d.x0, d.y0, d.z0]
    assert meta["rotation_deg"] == 0.0
    assert meta["parent_block_size_xyz"] == [d.dx, d.dy, d.dz]
    assert meta["sub_blocked"] is False
    assert meta["sub_block_size_xyz"] is None
    assert meta["codes"]["lith_code"] == {"0": "AND", "1": "VCL", "2": "POR", "3": "DYK"}
    assert meta["codes"]["domain_code"].startswith("lith_code *")


def test_block_csv_sidecar_references_the_mine_grid_definition(tmp_path: Path) -> None:
    ref = {"name": "grid", "file": "../mine_grid/mine_grid.json", "sha256": "ab" * 32}
    _, sidecar = BlockCsvExporter(mine_grid_ref=ref).export(_bundle(), tmp_path)
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    assert meta["mine_grid_definition"] == ref
    _, bare = BlockCsvExporter().export(_bundle(), tmp_path / "bare")
    assert "mine_grid_definition" not in json.loads(bare.read_text(encoding="utf-8"))


def test_block_csv_sidecar_states_the_estimation_parent_cell_of_a_graded_model(
    tmp_path: Path,
) -> None:
    # WS-A estimates per 30 x 30 x 10 m parent cell; the 10 m rows are its sub-blocks (ADR-0009)
    bundle = _bundle()
    blocks = bundle.blocks
    assert blocks is not None
    d = blocks.definition
    graded = InteropBundle(
        bundle.database,
        bundle.traces,
        bundle.surfaces,
        BlockModel(d, blocks.lithology, blocks.weathering, extra={"cu_ok": np.zeros(d.n_blocks)}),
        bundle.project,
    )
    parent = (3 * d.dx, 3 * d.dy, d.dz)
    _, sidecar = BlockCsvExporter(estimation_parent_m=parent).export(graded, tmp_path)
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    assert meta["parent_block_size_xyz"] == list(parent)
    assert meta["sub_block_size_xyz"] == [d.dx, d.dy, d.dz]
    assert meta["sub_blocked"] is True
    assert "inherit" in meta["estimation_support"]
    # an ungraded model keeps the plain regular-grid definition even when a parent is known
    _, plain = BlockCsvExporter(estimation_parent_m=parent).export(bundle, tmp_path / "plain")
    assert json.loads(plain.read_text(encoding="utf-8"))["sub_blocked"] is False
