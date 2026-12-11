"""AC21: permit vertex table, geodesic against planar area, regional data loaders and A3 sheets."""

import hashlib
from datetime import date
from pathlib import Path

import numpy as np
import pyogrio
import pytest

from porphyry_geomodel.infrastructure import external_data as ext
from porphyry_geomodel.infrastructure.maps.figures import MapRenderer, load_map_data
from porphyry_geomodel.infrastructure.maps.sheet import A3_MM, fit_extent
from porphyry_geomodel.infrastructure.ofr_deposits import deposit_layer, read_deposits
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace

OFR_HEADER = [
    "DepositID",
    "NameDeposit",
    "Country",
    "StateProvince",
    "Subtype",
    "AgeMY",
    "Tonnage",
    "Copper grade",
    "Molybdenum grade",
    "Gold grade",
    "Silver grade",
    "LongitudeDecimal",
    "LatitudeDecimal",
]


def _ofr_file(path: Path) -> Path:
    rows = [
        OFR_HEADER,
        [
            "1",
            "Batu Hijau",
            "Indonesia",
            "NTB",
            "Cu-Au",
            "3.7",
            "1000",
            "0.47",
            "0",
            "0.4",
            "0",
            "116.87",
            "-8.97",
        ],
        [
            "2",
            "Café Pit",
            "Philippines",
            "Benguet",
            "Cu",
            "0",
            "50",
            "0",
            "0",
            "0",
            "0",
            "120.6",
            "16.3",
        ],
        [
            "2",
            "Duplicate Id",
            "Philippines",
            "Benguet",
            "Cu",
            "0",
            "99",
            "0",
            "0",
            "0",
            "0",
            "120.6",
            "16.3",
        ],
        [
            "3",
            "Chuquicamata",
            "Chile",
            "II",
            "Cu-Mo",
            "33",
            "9000",
            "0.6",
            "0.02",
            "0",
            "0",
            "-68.9",
            "-22.3",
        ],
    ]
    text = "\r".join("\t".join(r) for r in rows) + "\r"
    path.write_bytes(text.encode("mac_roman"))
    return path


def test_permit_has_a_closed_vertex_table_in_dms_and_both_areas(
    gis_workspace: GisWorkspace,
) -> None:
    permit = gc.build_permit(gis_workspace.settings).execute()
    assert len(permit.vertices) >= 4
    table = permit.vertex_table_markdown()
    assert "Longitude (SRGI2013)" in table
    assert "SRGI2013 / UTM 50S" in table
    assert "°" in table
    assert "FICTIONAL" in table
    assert permit.area_geodesic_ha > 0
    # the site is 2 degrees west of the central meridian: UTM scale is 1.00025, so the area on
    # the grid is larger by about 0.05 %
    assert 0.03 < permit.difference_pct < 0.08
    assert permit.area_planar_ha != pytest.approx(permit.area_geodesic_ha, rel=1e-6)
    easting = np.array([v.easting for v in permit.vertices])
    assert easting.min() > 100_000
    assert easting.max() < 900_000


def test_permit_needs_three_vertices(gis_workspace: GisWorkspace) -> None:
    from porphyry_geomodel.application.build_permit import BuildPermit
    from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea

    s = gis_workspace.settings
    with pytest.raises(ValueError, match="three vertices"):
        BuildPermit(gc.build_crs_chain(s), PyprojGeodesicArea(), "X", [(114.9, -2.0)])


def test_permit_follows_wiup_practice_with_a_geodesic_area_in_hectares(
    gis_workspace: GisWorkspace,
) -> None:
    permit = gc.build_permit(gis_workspace.settings).execute()
    assert permit.edges_follow_graticule
    corners = {(v.lon_dms, v.lat_dms) for v in permit.vertices}
    assert ("114°55'20\"E", "1°59'55\"S") in corners

    # independent estimate: exact ellipsoidal area of a lon/lat rectangle (authalic function q)
    def band_m2(dlon_arcsec: float, lat1: float, lat2: float) -> float:
        a_, e2 = 6_378_137.0, 0.00669437999014
        e = e2**0.5

        def q(phi_deg: float) -> float:
            s_ = np.sin(np.radians(phi_deg))
            return float(
                (1 - e2) * (s_ / (1 - e2 * s_**2) - np.log((1 - e * s_) / (1 + e * s_)) / (2 * e))
            )

        return 0.5 * a_**2 * np.radians(dlon_arcsec / 3600) * abs(q(lat2) - q(lat1))

    south = -(1 + 59 / 60 + 55 / 3600)
    north = -(1 + 58 / 60 + 45 / 3600)
    notch_south = -(1 + 59 / 60 + 5 / 3600)
    expected_ha = (band_m2(80, south, north) - band_m2(25, notch_south, north)) / 10_000.0
    assert permit.area_geodesic_ha == pytest.approx(expected_ha, rel=0.0005)
    assert 400.0 < permit.area_geodesic_ha < 600.0
    assert "PP 96/2021" in permit.vertex_table_markdown()


def test_prospect_and_all_collars_lie_inside_the_permit(gis_workspace: GisWorkspace) -> None:
    from shapely.geometry import Point, Polygon

    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    poly = Polygon(permit.outline_utm)
    t = gc.build_transform(s)
    assert poly.contains(Point(t.utm_e0, t.utm_n0))
    import pandas as pd

    collars = pd.read_csv(s.paths.raw_dir / "collar.csv")  # delivered SRGI2013 / UTM 50S fixes
    e, n = collars["easting"].to_numpy(), collars["northing"].to_numpy()
    assert all(poly.contains(Point(a, b)) for a, b in zip(e, n, strict=True))


def test_ofr_reader_uses_mac_roman_zero_as_missing_and_first_duplicate(tmp_path: Path) -> None:
    deposits = read_deposits(_ofr_file(tmp_path / "ofr.txt"))
    assert [d["deposit_id"] for d in deposits] == ["1", "2"]  # Chile excluded, duplicate dropped
    assert deposits[1]["name"] == "Café Pit"
    assert deposits[0]["mo_pct"] is None
    assert deposits[0]["cu_pct"] == pytest.approx(0.47)
    layer = deposit_layer(tmp_path / "ofr.txt")
    assert layer.name == "ref_porphyry_deposit_pt"
    assert layer.epsg == 4326
    assert layer.synthetic is False
    assert "public domain" in layer.license


def test_external_download_is_cached_and_checksummed(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"hello porphyry")
    good = ext.ExternalFile(
        "a.bin", source.as_uri(), hashlib.sha256(b"hello porphyry").hexdigest(), "test"
    )
    folder = tmp_path / "cache"
    path, downloaded = ext.fetch(good, folder)
    assert downloaded
    assert path.read_bytes() == b"hello porphyry"
    source.unlink()  # a cache hit must not need the source any more
    assert ext.fetch(good, folder) == (path, False)
    path.write_bytes(b"corrupt")
    source.write_bytes(b"hello porphyry")
    assert ext.fetch(good, folder)[1] is True  # a corrupt cache entry is replaced
    bad = ext.ExternalFile("b.bin", source.as_uri(), "0" * 64, "test")
    with pytest.raises(ext.ChecksumError):
        ext.fetch(bad, folder)
    assert not (folder / "b.bin").exists()


def test_sources_file_lists_url_checksum_retrieval_and_license(tmp_path: Path) -> None:
    text = ext.sources_markdown(ext.FILES, date(2026, 1, 2), tmp_path)
    for f in ext.FILES:
        assert f.url in text
        assert f.sha256 in text
    assert "not retrieved" in text
    assert "to confirm on the landing page" in text


def test_fit_extent_picks_a_nice_scale_with_the_frame_aspect() -> None:
    xlim, ylim, scale = fit_extent((0.0, 0.0, 3000.0, 2000.0))
    assert scale == 20000  # 1:15,000 is not a standard scale (ADR-0035)
    frame_w = (xlim[1] - xlim[0]) / scale * 1000.0
    frame_h = (ylim[1] - ylim[0]) / scale * 1000.0
    assert frame_w / frame_h == pytest.approx(0.620 * A3_MM[0] / (0.800 * A3_MM[1]), rel=1e-6)
    assert xlim[0] < 0.0
    assert xlim[1] > 3000.0
    assert ylim[0] < 0.0
    assert ylim[1] > 2000.0


def test_a3_sheets_are_written_as_pdf_and_png_without_external_data(
    gis_workspace: GisWorkspace, tmp_path: Path
) -> None:
    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    publisher = gc.build_publisher(s)
    from porphyry_geomodel.application.build_permit import permit_layers

    publisher.publish(permit_layers(permit, s.gis.crs.utm_epsg))
    transform, conv = gc.build_transform(s), gc.build_crs_chain(s)
    lon, lat = conv.utm_to_geographic(np.array([transform.utm_e0]), np.array([transform.utm_n0]))
    data = load_map_data(
        publisher.path, None, None, (float(lon[0]), float(lat[0])), transform.rotation_deg
    )
    renderer = MapRenderer(conv, tmp_path / "maps", tmp_path / "figs", 40, 30, date(2026, 1, 1))
    written = renderer.render_all(data, permit)
    assert len(written) == 12  # per sheet: PDF, PNG, small PNG and the PDF copy next to it
    assert {p.suffix for p in written} == {".pdf", ".png"}
    for stem in ("01_permit_a3", "02_drill_plan_a3", "03_prospectivity_targets_a3"):
        copy = tmp_path / "figs" / f"{stem}.pdf"
        assert copy.read_bytes() == (tmp_path / "maps" / f"{stem}.pdf").read_bytes()
    pdf = next(p for p in written if p.suffix == ".pdf").read_bytes()
    box = pdf.decode("latin-1").split("/MediaBox")[1][:40]
    assert "1190.5" in box
    assert "841.8" in box
    big = next(p for p in written if p.parent.name == "maps" and p.suffix == ".png")
    from matplotlib.image import imread

    height, width = imread(big).shape[:2]
    assert abs(width - 420 / 25.4 * 40) <= 1
    assert abs(height - 297 / 25.4 * 40) <= 1
    layers = {str(n) for n, _ in pyogrio.list_layers(publisher.path)}
    assert {"permit_boundary_pl", "permit_vertex_pt"} <= layers


def test_qgis_styles_are_well_formed_and_cover_the_main_layers() -> None:
    import xml.etree.ElementTree as ET

    styles = Path(__file__).resolve().parents[3] / "gis" / "styles"
    names = {p.stem for p in styles.glob("*.qml")}
    expected = {"dh_collar_pt3d", "dh_trace_ln3d", "geochem_soil_pt", "target_drill_pl"}
    assert expected <= names
    for qml in styles.glob("*.qml"):
        root = ET.parse(qml).getroot()
        assert root.tag == "qgis"
        assert root.find("renderer-v2") is not None


def test_qgis_layout_template_is_an_a3_landscape_layout_with_the_disclaimer() -> None:
    import xml.etree.ElementTree as ET

    qpt = Path(__file__).resolve().parents[3] / "gis" / "qgis" / "permit_layout_a3.qpt"
    text = qpt.read_text(encoding="utf-8")
    assert ET.fromstring(text).tag == "Layout"
    assert "SYNTHETIC DATA" in text
    assert "EPSG:9490" in text


def _figure_text(sheet: object) -> str:
    fig = sheet.fig  # type: ignore[attr-defined]
    return "\n".join(t.get_text() for ax in fig.axes for t in ax.texts)


def test_orientation_diagram_carries_declination_convergence_date_and_dem_note(
    gis_workspace: GisWorkspace,
) -> None:
    from porphyry_geomodel.infrastructure.maps.sheet import A3Sheet, OrientationNote, SheetInfo

    note = OrientationNote(
        declination_deg=0.286,
        convergence_deg=0.0718,
        mine_rotation_deg=30.0,
        date="2026-12-10",
        model="WMM-2025",
        topography="Synthetic terrain model; no real DEM",
    )
    sheet = A3Sheet(
        SheetInfo("t", "s", "01 / 03", "p", "crs", date(2026, 1, 1)),
        gc.build_crs_chain(gis_workspace.settings),
    )
    sheet.orientation_diagram((0.70, 0.128, 0.275, 0.150), note)
    text = _figure_text(sheet)
    for expected in ("+0.29", "+0.072", "WMM-2025", "2026-12-10", "Synthetic terrain model"):
        assert expected in text, expected
    assert "exaggerated" in text


def test_permit_sheet_draws_the_overlays_and_the_overlap_table(
    gis_workspace: GisWorkspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    zones, report = gc.analyse_overlaps(s, permit)
    from porphyry_geomodel.application.analyse_overlaps import overlay_layers
    from porphyry_geomodel.application.build_permit import permit_layers
    from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
    from porphyry_geomodel.infrastructure.overlay_measure import ShapelyOverlayMeasure

    conv = gc.build_crs_chain(s)
    layers = permit_layers(permit, s.gis.crs.utm_epsg) + overlay_layers(
        zones, report, ShapelyOverlayMeasure(conv, PyprojGeodesicArea()), s.gis.crs.utm_epsg
    )
    publisher = gc.build_publisher(s)
    publisher.publish(layers)
    transform = gc.build_transform(s)
    data = load_map_data(publisher.path, None, None, (114.93, -1.99), transform.rotation_deg)
    assert len(data.forest) == 3
    assert len(data.parcels) == 6
    assert len(data.neighbour) == 1
    assert len(data.spatial_plan) == 5
    assert "SYNTHETIC" in report.to_markdown()
    from porphyry_geomodel.infrastructure.maps.sheet import A3Sheet

    legend_labels: list[str] = []
    original = A3Sheet.legend

    def record(self: A3Sheet, handles: object, *args: object, **kwargs: object) -> None:
        legend_labels.extend(h.get_label() for h in handles)  # type: ignore[attr-defined]
        original(self, handles, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(A3Sheet, "legend", record)
    scales: list[int] = []
    original_extent = A3Sheet.set_extent

    def spy(self: A3Sheet, *args: object, **kwargs: object) -> int:
        scales.append(original_extent(self, *args, **kwargs))  # type: ignore[arg-type]
        return scales[-1]

    monkeypatch.setattr(A3Sheet, "set_extent", spy)
    renderer = MapRenderer(
        conv, tmp_path / "maps", None, 40, 30, date(2026, 1, 1), overlap_text=report.to_text()
    )
    written = renderer.permit_map(data, permit)
    assert {p.suffix for p in written} == {".pdf", ".png"}
    assert scales == [10000]  # the 2.5 km permit fills the sheet at 1:10,000, not 1:20,000
    joined = "\n".join(legend_labels)
    assert "PPKH" in joined
    assert "Persetujuan Penggunaan Kawasan Hutan" in joined  # abbreviation spelled out (AC100d)
    for retired in ("borrow-use", "borrow use", "IPPKH", "pinjam pakai"):
        assert retired.lower() not in joined.lower(), retired


def test_permit_sheet_draws_the_unconstrained_and_constrained_pit_shells(
    gis_workspace: GisWorkspace, tmp_path: Path
) -> None:
    """Spec 005 AC86: both shell outlines on the A3 permit sheet, with a legend entry each."""
    import matplotlib.pyplot as plt

    from porphyry_geomodel.application.build_permit import permit_layers
    from porphyry_geomodel.infrastructure.maps.figures import draw_pit_shells
    from tests.integration.gis.conftest import stand_in_pit_shells

    s = gis_workspace.settings
    permit = gc.build_permit(s).execute()
    publisher = gc.build_publisher(s)
    publisher.publish([*permit_layers(permit, s.gis.crs.utm_epsg), stand_in_pit_shells(s)])
    transform = gc.build_transform(s)
    data = load_map_data(publisher.path, None, None, (114.93, -1.99), transform.rotation_deg)
    assert list(data.pit_shells["shell_id"]) == ["UNCONSTRAINED", "CONSTRAINED"]
    fig, ax = plt.subplots()
    handles = draw_pit_shells(ax, data.pit_shells)
    plt.close(fig)
    labels = [h.get_label() for h in handles]
    assert labels == [
        "Pit shell, unconstrained (illustrative RPEEE)",
        "Pit shell, constrained (illustrative RPEEE)",
    ]
    renderer = MapRenderer(gc.build_crs_chain(s), tmp_path / "maps", None, 40, 30, date(2026, 1, 1))
    written = renderer.permit_map(data, permit)
    assert {p.suffix for p in written} == {".pdf", ".png"}
