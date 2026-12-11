# Spec 005, workstream E: cartographic standards (AC100 to AC102)

Status: Implemented on `phase4/cartography` (2026-12-11) · Extends specs 001 to 004 (AC1–AC83 still apply) · Merged into
`specs/005-third-review-remediation.md` at integration · Owner: Romi Julianto

## 1. Why

The map sheets and 3D figures of the project are evidence for a mining GIS role, so a mine surveyor
or a permit officer will read them as maps first. Four things would stop that reader:

- **Arbitrary or unstated scale.** The A3 sheets pick a scale from a list that contains
  1:7,500 and 1:15,000, and the QGIS layouts zoom to the permit extent, which prints at a scale
  such as 1:10,695. A scale bar that is correct on a screen is not a scale statement.
- **One coordinate system on the face of the sheet.** The graticule is drawn, but the sheet draws
  no projected grid lines, and its grid note does not name the datum, the projection and the zone.
- **Fonts and terms by default.** Text uses whatever the library defaults to; PDFs embed Type 3
  fonts; the QGIS layouts name a Windows-only font; one QGIS legend entry still says "borrow-use
  approval", the wording that PP 23/2021 retired (ADR-0020).
- **3D figures in perspective.** A perspective view has no single scale, so a scale bar on it is
  indicative at best.

Everything stays synthetic and fictional (ADR-0003). QGIS stays an external optional tool (ADR-0025).
No new runtime or dev dependency is added.

## 2. Acceptance criteria

### AC100: map sheets (matplotlib A3 sheets and the QGIS layouts)

Each sub-criterion is checked by a test unless it says "by inspection".

| AC | Criterion |
|---|---|
| AC100a | **Standard scale.** A sheet is drawn at a denominator from the standard list `1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000` (1-2-5 series and 1:2,500 and 1:25,000), the smallest one at which the extent fits. The scale is printed as a ratio ("1:10,000") in the title block, with the scale bar and a statement of its length on paper. The bar is a round number of metres, and its length on A3 in millimetres times the denominator equals that number of metres. The frame's physical size at that denominator matches the axes limits (the sheet is true to scale at A3). The QGIS permit layout is set to a standard scale, the atlas uses predefined standard scales, and no layout is left at an arbitrary scale. |
| AC100b | **Two coordinate systems.** Each sheet shows projected grid lines and labels in SRGI2013 / UTM zone 50S metres, at an interval that follows the scale (about 4 to 5 cm on paper), and a geographic graticule in degrees, minutes and seconds (labels match `D°MM'SS"H`), both labelled. A grid note names the CRS (EPSG:9490), the datum (SRGI2013, ITRF2008 epoch 2012.0), the projection (Transverse Mercator, zone 50S, central meridian 117 deg E) and the graticule CRS. The QGIS layouts carry both grids, the geographic one annotated in DMS. |
| AC100c | **Fonts.** The matplotlib sheets set DejaVu Sans (text) and DejaVu Sans Mono (tables) explicitly, both shipped with matplotlib and so available offline, with no generic family in the list. The PDF embeds them as TrueType subsets and contains no Type 3 font and no other font. The QGIS layouts set the same family explicitly, register it from the matplotlib that ships inside the QGIS Python (no system font is assumed), and the README states what QGIS substitutes where the family is missing. The embedding of the committed QGIS PDF is checked too. |
| AC100d | **Current terms.** Every legend, label and note on the sheets and in the QGIS project says PPKH (Persetujuan Penggunaan Kawasan Hutan, forest-area use approval) and never "borrow-use", "pinjam pakai" or "IPPKH" as a current instrument. The sheet legend spells the abbreviation out once. Source: ADR-0020 and `docs/indonesian-data-sources.md` (PP 23/2021 Pasal 1 angka 32 and Pasal 94(1); Pasal 301 huruf c revokes PP 24/2010, the regulation of the former borrow-use permit). |
| AC100e | **Output.** The vector PDF is the primary output: A3 (1190.55 x 841.89 pt), deterministic (no creation date) and committed with the small PNG preview in `docs/figures/`. The full-size PNG (default 200 dpi at A3, written to `outputs/maps/`, not committed) is print-adequate. File sizes are stated in the ADR. The QGIS renders gain a PDF of the permit layout next to the atlas PDF. |
| AC100f | **Title block and furniture.** Each sheet carries a title block with project, sheet title, scale, CRS, date, data source and "SYNTHETIC DATA, FICTIONAL LOCATION"; a north diagram with grid north, true north and magnetic north (and mine north) using the convergence and declination the pipeline already computes (`docs/geodesy.md`), with the model and date; a legend; and a locator inset. The QGIS layouts carry the same items except the locator inset, which they never had and which this workstream does not add (TD-035). The pipeline writes the orientation values next to the maps so that the QGIS script reads them instead of repeating them. |

### AC101: 3D views

| AC | Criterion |
|---|---|
| AC101a | **Orthographic figures.** Every static 3D figure is also written as an orthographic (parallel-projection) view, `<name>_ortho.png`. Its scale bar is drawn in the image plane, so its length on the image is exact: bar length in metres divided by the metres per pixel of the parallel scale. A test fixes the camera and checks the bar's length and that it is perpendicular to the viewing direction. |
| AC101b | **Honest foreshortening.** An orthographic oblique view foreshortens each axis differently. The figure states the foreshortening factor of X, Y and Z (the length on the image of a unit vector, from the camera), and a test checks known values (a plan view gives 1, 1, 0). |
| AC101c | **Perspective views are labelled.** The perspective figures stay, with the caption "perspective, scale indicative". All 3D figures keep the mine-grid axes, a scale bar and the north arrow. |

### AC102: QGIS and documents

| AC | Criterion |
|---|---|
| AC102a | **Rebuild.** `gis/qgis/porphyry_geomodel.qgz`, its renders and the atlas PDF are rebuilt headless with QGIS 4.2.3 (`QT_QPA_PLATFORM=offscreen`, no GUI) from the default run, and committed. |
| AC102b | **QGIS layouts follow AC100.** Standard scale, DMS graticule beside the UTM grid, explicit font, PPKH term, title block with scale ratio, CRS note, source, date and the disclaimer, and the north diagram. |
| AC102c | **Test.** The stdlib test of the `.qgz` checks the new items by their ids, the standard scale of the permit layout, the predefined scales, the two grids, the font family, and that no label says "borrow-use". |
| AC102d | **Documents.** ADR-0032 records the cartographic standards (scales, grids, fonts, terms, output format, orthographic views); TD-035 and TD-036 record what stays open; README map rows, `docs/geodesy.md` Section 10, `docs/limitations.md`, `gis/qgis/README.md` and the changelog are updated. |

## 3. Out of scope

A cartographic style guide for real regulatory submissions (the sheets are illustrations of method),
a DEM or contours (workstream A), the pit outline (workstream A adds it to the permit sheet), the
web viewer's camera, and any claim that a sheet meets a real agency's format.

## 4. Status (workstream branch, 2026-12-11)

| AC | Status | Evidence |
|---|---|---|
| AC100a | Met | all three sheets and the QGIS permit layout at 1:10,000, the atlas at 1:5,000 (T01); `tests/unit/infrastructure/test_map_sheet_standards.py`, `test_qgis_project_files.py` |
| AC100b | Met | UTM grid every 500 m and DMS graticule on every sheet; grid note in the title block; `geo_grid` in the QGIS layouts |
| AC100c | Met | DejaVu Sans / Mono, TrueType subsets, no Type 3; QGIS PDFs embed DejaVu Sans; QGIS fallback on another machine not tested (TD-035) |
| AC100d | Met | PPKH spelled out in the permit legend and in the QGIS forest legend; no retired term in the map code or the project |
| AC100e | Met | PDFs 174, 244 and 179 kB in `docs/figures/`; 200 dpi PNGs in `outputs/maps/`; sizes in ADR-0032 |
| AC100f | Met | title block, north diagram, legend, inset on the matplotlib sheets; title block and diagram in the QGIS layouts; **no locator inset in QGIS** (TD-035) |
| AC101a-c | Met | `*_ortho.png` for the four static 3D figures; perspective figures captioned |
| AC102a-d | Met | QGIS 4.2.3 rebuild, stdlib tests, ADR-0032, TD-035 and TD-036 |
