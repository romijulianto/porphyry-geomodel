# ADR-0035: Cartographic standards for the map sheets, the QGIS layouts and the 3D views

Status: Accepted (2026-12-11) · Refines ADR-0013 (permit sheet), ADR-0025 decisions 1 and 4 (QGIS
layouts, 3D figure cartography) · Uses the PPKH wording of ADR-0020 · Spec 005 workstream E,
AC100 to AC102

## Context

The third review read the sheets as maps. The A3 sheets picked their scale from a list that held
1:7,500 and 1:15,000 and the permit sheet printed at 1:15,000; the QGIS permit layout printed at
1:10,695, an arbitrary result of zooming to the extent. The sheets drew a graticule but no
projected grid lines and did not name the datum or the projection. Text used library defaults, the
PDFs embedded Type 3 fonts, the QGIS layouts named a Windows-only font, and one QGIS legend entry
still said "borrow-use approval", the wording PP 23/2021 retired (ADR-0020). The 3D figures were
perspective views, where a scale bar can only be indicative.

## Decisions

1. **Standard print scales.** Sheets use `STANDARD_SCALES = 1000, 2000, 2500, 5000, 10000, 20000,
   25000, 50000, 100000` (the 1-2-5 series plus 1:2,500 and 1:25,000) and take the smallest one at
   which the extent fits. An extent that needs a smaller scale than 1:100,000 raises an error; there
   is no arbitrary fallback. The list is a cartographic convention. It overlaps the Rupabumi
   Indonesia scales of PP 45/2021 Pasal 11 ayat (1) (1:1,000, 1:5,000, 1:25,000, 1:50,000,
   1:250,000, 1:1,000,000; Pasal 11 ayat (3) allows other scales), read on
   <https://pasal.id/peraturan/pp/pp-no-45-tahun-2021> on 2026-12-11. That page is an OCR text copy
   marked "not yet reviewed", so the article is quoted from it and not independently confirmed
   against the official gazette; no sheet claims to meet a regulatory scale (TD-035). The permit
   sheet is drawn with a 2 % margin so that the 2.5 km permit fills a sheet at 1:10,000 (6 mm of
   margin on the long side) instead of dropping to 1:20,000.
   *Alternatives rejected:* the largest scale at which the extent fits, whatever it is (rejected:
   unreadable ratio); 1:7,500 and 1:15,000 kept (rejected: not in the preferred series).
2. **The sheet is true to scale, and the bar says so.** The axes span exactly `scale x frame`
   metres, so a 1:1 print of the A3 sheet measures correctly. The scale bar is a two-segment bar of
   a round number of metres (1, 2 or 5 times a power of ten) whose paper length is at most 50 mm
   (40 to 50 mm at every standard scale), drawn in the title block's scale cell in an axes that is
   exactly that many millimetres wide, with "1:N" and the paper length printed next to it. A test
   checks the axes width in millimetres against the metres the bar spans.
3. **Two coordinate systems on every sheet.** Grey projected grid lines in SRGI2013 / UTM zone 50S
   metres at an interval that follows the scale (50 m at 1:1,000 to 5,000 m at 1:100,000, 4 to 5 cm
   on paper; 500 m at 1:10,000), labelled bottom and left, and a blue dashed SRGI2013 geographic
   graticule labelled in degrees, minutes and seconds, top and right. The title block states
   EPSG:9490, the datum (SRGI2013, ITRF2008, epoch 2012.0; ADR-0020), the projection (Transverse
   Mercator, zone 50S, central meridian 117 deg E, checked against PROJ's definition of EPSG:9490
   on 2026-12-11), the graticule CRS (EPSG:9470) and the grid spacing.
4. **Fonts are explicit and embedded.** matplotlib sheets set DejaVu Sans (text) and DejaVu Sans
   Mono (tables) in `rcParams`, with a one-entry family list, and PDF fonttype 42, so the PDF holds
   TrueType subsets and no Type 3 font. DejaVu ships with matplotlib, so it exists offline in this
   environment; its licence allows embedding. The PDF carries no creation date, so the same inputs
   give the same bytes. The QGIS layouts name DejaVu Sans in every text format. The build script
   registers it from the matplotlib that ships inside the QGIS Python and stops if it is missing, and
   the PDFs are exported with text as text so the font is embedded; the `.qgz` stores only the family
   name. On a machine without that family QGIS substitutes a default font and flags it in the layout;
   this was not tested (TD-035). VTK text in the 3D figures uses PyVista's built-in font (TD-036).
5. **Terms.** PPKH (Persetujuan Penggunaan Kawasan Hutan, forest-area use approval; PP 23/2021 Pasal 1
   angka 32 and Pasal 94 ayat (1), `docs/indonesian-data-sources.md`) is spelled out once on each
   sheet that shows forest status, and "borrow-use", "pinjam pakai" and "IPPKH" appear nowhere in the
   map code or the QGIS project (tests scan both).
6. **PDF first.** The vector PDF is the primary output of every sheet: committed in `docs/figures/`
   beside the 50 dpi preview PNG (the PNG stays a preview for the README and the site). The
   full-size PNG is written to `outputs/maps/` at 200 dpi (the default rises from 150), print-adequate
   at A3 and not committed. Sizes on the default data: sheet PDFs 174 kB (permit), 244 kB (drill
   plan) and 179 kB (targets); full-size PNGs 647, 833 and 572 kB; previews 117, 146 and 108 kB;
   QGIS `permit_a3.pdf` 48 kB, `target_atlas_a3.pdf` 1.7 MB (it embeds the raster), PNG previews at
   110 dpi 383 and 652 kB.
7. **Title block and furniture.** Every sheet: project, sheet title and number, scale ratio and
   bar, CRS and grid note, data source, date and the disclaimer; legend with the grid entries;
   locator inset (matplotlib sheets); north arrow plus a north diagram of true, grid, magnetic and
   mine north with the convergence and declination from `docs/geodesy.md`. `pgm maps` writes those
   angles to `outputs/maps/orientation.json` and the QGIS script reads them, so the two products
   cannot disagree. Convergence and declination are drawn 12 times too large, as stated on the
   diagram.
8. **QGIS follows the same standards.** The permit layout is snapped to a standard scale with
   `setScale`, the atlas uses the Predefined mode with the project's scale list (and the layout's
   predefined scales), both grids are present (`utm_grid`, `geo_grid` in DMS; the atlas grids are
   data-defined from `@map_scale`), and the layouts carry the title block and diagram. A test
   compares the scale and grid-spacing tables of the script and the package by parsing the script's
   source, since the script cannot import the package.
9. **Orthographic 3D figures.** Each static 3D figure is also drawn with a parallel-projection
   camera as `<name>_ortho.png`. The scale bar lies in the image plane (perpendicular to the viewing
   direction), so its image length is exact; the figure states the foreshortening of X, Y and RL (RL
   includes any vertical exaggeration), computed from the camera. The perspective figures stay for
   depth and are captioned "perspective, scale indicative". A true scale on every axis would need
   plan and section views; the oblique views keep one image of the model (TD-036).

## Consequences

- The permit sheet is 1:10,000 where it was 1:15,000, and the QGIS permit layout 1:10,000 where it
  was 1:10,695. The drill-plan and target sheets are also at 1:10,000.
- A pit outline (workstream A) is added to the permit sheet as one more layer in `permit_map`
  before `finish_map`; the scale list, the grid and the title block do not change.
- A new standard scale needs the same row in `sheet.py` and `build_project.py` (a test fails
  otherwise).
- The QGIS atlas bar is fitted to 40 to 52 mm and so is not always a 1-2-5 length; the permit bar is.
- The pipeline's `maps` step now also writes `outputs/maps/orientation.json`.
