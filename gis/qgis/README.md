# QGIS deliverables (optional, desktop GIS)

A QGIS project, an A3 permit layout, a drill-target atlas and a Processing model for the pipeline's
GeoPackage. **Everything here is synthetic and the location is fictional.** QGIS is an external
desktop tool: the repository's own runtime and tests have no dependency on it, and the scripts below
run with the Python that ships with QGIS, not with `uv`.

| File | What it is |
|---|---|
| `porphyry_geomodel.qgz` | The QGIS project: 15 GeoPackage layers (among them `bm_pit_shell_pl`, the unconstrained and the constrained pit shell) and the prospectivity raster, styled, in groups; two map themes (`permit_overview`, `target_atlas`); the layouts below |
| layout `permit_a3` | A3 landscape permit map at the standard scale 1:10,000: title block (project, sheet, scale ratio, CRS and grids, source, date), legend, scale bar, north arrow and north diagram (true, grid, magnetic and mine north), SRGI2013 / UTM 50S grid (every 500 m, grey) beside a DMS graticule (SRGI2013 geographic, every 30", blue dashed), permit corner table, "SYNTHETIC DATA" disclaimer |
| layout `target_atlas_a3` | The same furniture with an atlas: one page per row of `target_drill_pl`, sorted by rank, each page zoomed to its target and snapped to a predefined standard scale (the project's scale list), grid spacing following the page's scale, with the target facts and rationale |
| `renders/` | The layouts rendered from the project: `permit_a3.pdf` and `target_atlas_a3.pdf` (the vector print files, DejaVu Sans embedded) and PNG previews at 110 dpi: `permit_a3.png`, `atlas_<target>.png` (one per target) |
| `permit_overlap_ha.model3` | Processing model: permit overlap with one overlay layer, hectares per class |
| `overlap_comparison.md` | The model run on every overlay and compared with the pipeline's `permit_overlap_tbl` |
| `build_project.py`, `build_model.py`, `compare_overlap.py` | The scripts that produce the files above |
| `build_permit_layout.py`, `permit_layout_a3.qpt` | The earlier layout template (spec 003), kept as it was |

The data sources are **relative**: the project sits in `gis/qgis/` and reads
`../../outputs/gis/porphyry_geomodel.gpkg` (layer by layer) and `../../outputs/gis/target_prospectivity.tif`.
`outputs/` is not committed, so run the pipeline first; QGIS shows broken layers otherwise.

## Rebuild

QGIS 4.2.3 is installed at `C:\Program Files\QGIS 4.2.3`; adjust the path for another install.

```powershell
uv run pgm all --config configs/default.yaml          # writes outputs/gis/ and outputs/maps/orientation.json
$env:QT_QPA_PLATFORM = "offscreen"                     # no window is opened
$env:QT_QPA_FONTDIR  = "C:\Windows\Fonts"              # text in the renders needs a font directory
$py = "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat"
& $py gis/qgis/build_project.py                        # project, layouts, renders
& $py gis/qgis/build_model.py                          # permit_overlap_ha.model3
uv run python gis/qgis/compare_overlap.py              # runs the model with qgis_process, writes overlap_comparison.md
```

`build_project.py --gpkg outputs/ci-small/gis/porphyry_geomodel.gpkg --out <elsewhere>.qgz
--renders <dir>` builds from the small configuration without touching the committed files. The
script writes the project, removes the two things QGIS stores that do not belong in a committed
file (an absolute path for the atlas coverage layer, the saving user's login), then renders. The
committed project and renders come from the default configuration (120 holes, one ranked target,
so the atlas has one page: it grows with the number of targets).

## Cartographic standards (ADR-0032)

- **Scale.** The permit layout is snapped to 1:10,000 (`setScale`, centre kept), and the atlas
  uses the *Predefined* scaling mode with the project's scale list, so no page prints at an
  arbitrary scale such as 1:10,695. The list is the same as in the matplotlib sheets
  (1:1,000 ... 1:100,000, 1-2-5 series plus 1:2,500 and 1:25,000); a test compares the two.
- **Grids.** `utm_grid` (EPSG:9490, metres, annotated left and bottom) and `geo_grid` (EPSG:9470,
  degrees-minutes-seconds, annotated top and right). The atlas grids are data-defined from
  `@map_scale`.
- **Font.** Every text format names **DejaVu Sans**. The build script registers it from the
  matplotlib that ships inside the QGIS Python (`QFontDatabase.addApplicationFont`) and stops if the
  family is missing, so the build never prints in a fallback by accident. The `.qgz` stores only the
  family name: on a machine without DejaVu Sans, QGIS substitutes a default font and flags the
  missing font in the layout (not tested here; install DejaVu Sans to reproduce the renders).
  `QT_QPA_FONTDIR` is still needed offscreen on Windows. The PDFs embed the font as TrueType.
- **Terms.** The forest legend says PPKH and spells it out (Persetujuan Penggunaan Kawasan Hutan,
  forest-area use approval; ADR-0020).
- **North diagram.** Reads `outputs/maps/orientation.json` (convergence, declination, mine-grid
  rotation, model and date), which `pgm maps` writes; the build stops if it is missing.

## Using the Processing model

```powershell
& "C:\Program Files\QGIS 4.2.3\bin\qgis_process-qgis.bat" run gis/qgis/permit_overlap_ha.model3 `
  --ellipsoid=EPSG:7030 `
  "--PERMIT=outputs/gis/porphyry_geomodel.gpkg|layername=permit_boundary_pl" `
  "--OVERLAY=outputs/gis/porphyry_geomodel.gpkg|layername=land_forest_pl" `
  --overlap_table=outputs/overlap_forest.csv
```

Steps: `native:intersection` (overlay cut by the permit, keeping `code`), `native:fieldcalculator`
(`$area / 10000`), `native:aggregate` (sum per `code`), `native:dropgeometries` (a plain table).
**Pass `--ellipsoid`:** `$area` is ellipsoidal only on the ellipsoid given to the run (WGS 84,
`EPSG:7030`, as in the pipeline's geodesic area); without it the area is planar on UTM and differs
by the order of 0.05 % (the permit shows +0.051 %; not measured for the overlays). Any overlay layer with a `code` field works (`land_forest_pl`,
`land_spatialplan_pl`, `land_neighbourpermit_pl`, `land_parcel_pl`). The ArcGIS Pro tools that do
the same steps are in
[`docs/commercial-software-equivalence.md`](../../docs/commercial-software-equivalence.md), section 2.5
(no use of ArcGIS Pro is claimed).

**Result against the pipeline (default data, 2026-12-11):** all nine classes agree to 0.0005 ha
or better (largest difference 0.0005 ha), see `overlap_comparison.md`. The pipeline's remainder
classes (`APL`, `NONE`) are not polygons and have no counterpart in the model.

## Version compatibility (read this before sharing the project)

- The project and the model were built and **opened again (read-back check) with QGIS 4.2.3 only**.
  That is the minimum version this repository states: **QGIS 4.2.3 or later**.
- A project saved by QGIS 4 **may not open correctly in QGIS 3.x**, and this was **not tested**: no
  QGIS 3.x is installed here. QGIS does not promise that older versions read newer projects; the
  developer list reports cases where a project saved by a newer 3.x lost its CRS in an older one
  (<https://lists.osgeo.org/pipermail/qgis-developer/2025-June/067624.html>, found by search,
  not independently verified). If a team is on 3.x, rebuild from the GeoPackage instead.
- The scripts use the QGIS 4 / Qt 6 Python API (scoped enums) and are not expected to run on 3.x
  unchanged.
- Rendering needs a font directory when run offscreen on Windows (`QT_QPA_FONTDIR`), otherwise the
  text prints as boxes.
