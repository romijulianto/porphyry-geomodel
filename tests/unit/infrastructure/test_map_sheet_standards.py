"""AC100: standard scales, two coordinate systems, explicit fonts, current terms, title block."""

import re
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pytest

from porphyry_geomodel.infrastructure.crs_chain import PyprojCrsChain
from porphyry_geomodel.infrastructure.maps import figures
from porphyry_geomodel.infrastructure.maps.sheet import (
    A3_MM,
    GRID_INTERVAL_M,
    MAP_RECT,
    SHEET_FONT,
    SHEET_MONO,
    STANDARD_SCALES,
    A3Sheet,
    SheetInfo,
    fit_extent,
    scale_bar_length,
)

SITE_LONLAT = (114.932, -1.989)
DMS_LABEL = re.compile(r"^\d{1,3}°\d{2}'\d{2}(\.\d)?\"[NSEW]$")
FORBIDDEN_TERMS = ("borrow-use", "borrow use", "ippkh", "pinjam pakai")


@pytest.fixture(scope="module")
def conv() -> PyprojCrsChain:
    return PyprojCrsChain()


def _site_bounds(conv: PyprojCrsChain, half_m: float) -> tuple[float, float, float, float]:
    e, n = conv.geographic_to_utm(np.array([SITE_LONLAT[0]]), np.array([SITE_LONLAT[1]]))
    e0, n0 = float(e[0]), float(n[0])
    return e0 - half_m, n0 - half_m, e0 + half_m, n0 + half_m


def _sheet(conv: PyprojCrsChain, half_m: float = 1100.0) -> A3Sheet:
    info = SheetInfo(
        "Test sheet",
        "subtitle",
        "01 / 03",
        "Project (fictional)",
        "SRGI2013 / UTM zone 50S (EPSG:9490)",
        date(2026, 12, 11),
        data_source="Synthetic data",
    )
    sheet = A3Sheet(info, conv)
    sheet.set_extent(_site_bounds(conv, half_m))
    return sheet


def test_standard_scales_are_the_1_2_5_series_and_two_and_a_half_and_twenty_five_thousand() -> None:
    assert STANDARD_SCALES == (1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000)
    for bad in (7500, 15000):
        assert bad not in STANDARD_SCALES
    assert set(GRID_INTERVAL_M) == set(STANDARD_SCALES)


@pytest.mark.parametrize(
    ("width_m", "expected"),
    [
        (800.0, 5000),
        (2000.0, 10000),
        (2400.0, 10000),
        (4000.0, 20000),
        (6500.0, 25000),
        (7000.0, 50000),
    ],
)
def test_the_smallest_standard_scale_that_fits_is_chosen(width_m: float, expected: int) -> None:
    margin = 0.0
    _xlim, _ylim, scale = fit_extent((0.0, 0.0, width_m, width_m * 0.5), margin)
    assert scale == expected, scale
    # one step smaller would not fit
    smaller = [s for s in STANDARD_SCALES if s < scale]
    if smaller:
        frame_w_m = MAP_RECT[2] * A3_MM[0] / 1000.0 * smaller[-1]
        frame_h_m = MAP_RECT[3] * A3_MM[1] / 1000.0 * smaller[-1]
        assert width_m > frame_w_m or width_m * 0.5 > frame_h_m


def test_an_extent_larger_than_the_largest_scale_is_refused_not_given_an_arbitrary_scale() -> None:
    with pytest.raises(ValueError, match="standard scale"):
        fit_extent((0.0, 0.0, 300_000.0, 100_000.0), 0.0)


def test_the_sheet_is_true_to_scale_on_a3(conv: PyprojCrsChain) -> None:
    sheet = _sheet(conv)
    assert sheet.scale in STANDARD_SCALES
    sheet.fig.canvas.draw()
    box = sheet.ax.get_window_extent()
    dpi = sheet.fig.dpi
    width_mm = box.width / dpi * 25.4
    height_mm = box.height / dpi * 25.4
    x0, x1 = sheet.ax.get_xlim()
    y0, y1 = sheet.ax.get_ylim()
    assert (x1 - x0) / (width_mm / 1000.0) == pytest.approx(sheet.scale, rel=1e-3)
    assert (y1 - y0) / (height_mm / 1000.0) == pytest.approx(sheet.scale, rel=1e-3)
    plt.close(sheet.fig)


@pytest.mark.parametrize("scale", STANDARD_SCALES)
def test_the_scale_bar_is_a_round_number_of_metres_whose_paper_length_matches(scale: int) -> None:
    length_m, paper_mm = scale_bar_length(scale)
    assert paper_mm == pytest.approx(length_m / scale * 1000.0)
    mantissa = length_m / 10 ** np.floor(np.log10(length_m))
    assert round(mantissa, 6) in (1.0, 2.0, 5.0)
    assert 40.0 <= paper_mm <= 100.0
    assert scale_bar_length(scale, 50.0)[1] >= 40.0


def test_the_drawn_scale_bar_is_true_at_a3_and_states_the_ratio_and_its_paper_length(
    conv: PyprojCrsChain,
) -> None:
    sheet = _sheet(conv)
    sheet.finish_map()
    sheet.title_block()
    length_m, paper_mm = sheet.scale_bar
    assert sheet.scale_axes is not None
    texts = [t.get_text() for t in sheet.scale_axes.texts]
    assert any(f"{paper_mm:.0f} mm" in t and f"1:{sheet.scale:,}" in t for t in texts), texts
    assert any(t.startswith(f"{length_m:,.0f}") for t in texts), texts
    bar_width = sum(p.get_width() for p in sheet.scale_axes.patches if p.get_gid() == "scale_bar")
    assert bar_width == pytest.approx(length_m)
    # the axes are paper_mm wide on the A3 page and span length_m metres: true to scale
    sheet.fig.canvas.draw()
    box = sheet.scale_axes.get_window_extent()
    width_mm = box.width / sheet.fig.dpi * 25.4
    assert width_mm == pytest.approx(paper_mm, rel=1e-3)
    assert length_m / (width_mm / 1000.0) == pytest.approx(sheet.scale, rel=1e-3)
    plt.close(sheet.fig)


def test_the_sheet_draws_utm_grid_lines_and_a_dms_graticule_with_both_labelled(
    conv: PyprojCrsChain,
) -> None:
    sheet = _sheet(conv)
    sheet.finish_map()
    ax = sheet.ax
    interval = GRID_INTERVAL_M[sheet.scale]
    ticks = ax.get_xticks()
    assert len(ticks) >= 3
    assert all(abs(t / interval - round(t / interval)) < 1e-9 for t in ticks)
    assert any(line.get_gid() == "utm_grid" for line in ax.lines)
    assert any(line.get_gid() == "graticule" for line in ax.lines)
    labels = [t.get_text() for t in ax.texts if "°" in t.get_text()]
    east = [s for s in labels if s.endswith(("E", "W"))]
    south = [s for s in labels if s.endswith(("N", "S"))]
    assert len(east) >= 2
    assert len(south) >= 2
    assert all(DMS_LABEL.match(s) for s in labels), labels
    plt.close(sheet.fig)


def test_the_title_block_carries_every_required_field(conv: PyprojCrsChain) -> None:
    sheet = _sheet(conv)
    sheet.finish_map()
    sheet.title_block()
    text = "\n".join(t.get_text() for t in sheet.fig.texts)
    for required in (
        "Test sheet",
        "Project (fictional)",
        f"1:{sheet.scale:,}",
        "EPSG:9490",
        "2026-12-11",
        "DATA SOURCE",
        "Synthetic data",
        "SYNTHETIC DATA",
        "FICTIONAL LOCATION",
        "Transverse Mercator",
        "central meridian 117",
        "SRGI2013",
        "EPSG:9470",
        f"{GRID_INTERVAL_M[sheet.scale]:,} m",
    ):
        assert required in text, required
    plt.close(sheet.fig)


def test_the_font_is_dejavu_sans_set_explicitly_and_embedded_as_truetype(
    conv: PyprojCrsChain, tmp_path: Path
) -> None:
    sheet = _sheet(conv)
    sheet.finish_map()
    sheet.title_block()
    sheet.text_panel((0.70, 0.40, 0.27, 0.10), "E 1 2 3\nN 4 5 6")
    pdf, png = tmp_path / "a.pdf", tmp_path / "a.png"
    sheet.save(pdf, png, 40)
    data = pdf.read_bytes()
    text = data.decode("latin-1")
    fonts = set(re.findall(r"/BaseFont\s*/(?:[A-Z]{6}\+)?([A-Za-z0-9-]+)", text))
    assert fonts, "no font found in the PDF"
    assert {SHEET_FONT.replace(" ", ""), SHEET_MONO.replace(" ", "")} <= fonts
    assert all(f.startswith("DejaVuSans") for f in fonts), fonts
    assert "/Type3" not in text
    assert "/FontFile2" in text  # TrueType program embedded
    assert "/CreationDate" not in text  # deterministic output
    box = text.split("/MediaBox")[1][:40]
    assert "1190.5" in box
    assert "841.8" in box


def test_the_rc_family_list_has_no_generic_fallback(conv: PyprojCrsChain) -> None:
    sheet = _sheet(conv)
    assert plt.rcParams["font.family"] == [SHEET_FONT]
    assert plt.rcParams["pdf.fonttype"] == 42
    plt.close(sheet.fig)


def test_the_forest_legend_uses_ppkh_and_no_retired_term() -> None:
    labels = [label for _code, _c, _h, label in figures.FOREST_STYLES]
    assert any("PPKH" in label for label in labels)
    assert "Persetujuan Penggunaan Kawasan Hutan" in figures.PPKH_NOTE
    assert "PPKH" in figures.PPKH_NOTE
    for text in [*labels, figures.PPKH_NOTE, figures.CRS_NOTE, figures.PROJECT]:
        assert not any(term in text.lower() for term in FORBIDDEN_TERMS), text


def test_no_retired_term_appears_in_the_map_code() -> None:
    root = Path(figures.__file__).parent
    for source in root.glob("*.py"):
        text = source.read_text(encoding="utf-8").lower()
        assert not any(term in text for term in FORBIDDEN_TERMS), source.name


def test_the_orientation_note_is_written_next_to_the_maps_for_the_qgis_script(
    tmp_path: Path,
) -> None:
    import json

    from porphyry_geomodel.infrastructure.maps.sheet import OrientationNote

    note = OrientationNote(0.286, 0.0718, 27.0, "2026-12-10", "WMM-2025", "Synthetic terrain")
    path = note.write_json(tmp_path / "maps" / "orientation.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {
        "declination_deg": 0.286,
        "convergence_deg": 0.0718,
        "mine_rotation_deg": 27.0,
        "date": "2026-12-10",
        "model": "WMM-2025",
        "topography": "Synthetic terrain",
    }
