# Spec 005: Third remediation iteration (phase 4)

Status: Accepted (2026-12-11) · Extends specs 001 to 004 (AC1–AC83 still apply) · Owner: Romi Julianto

## 1. Why

AC83 asked for a blind re-review after phase 3. The third independent AI reviewer rated the
repository **7/10** as evidence for a GIS Senior Engineer role, with a weighted rubric total of
**7.9**. That is still below the 8.5 target, so one more iteration addresses the gaps the reviewer
named.

- **The 3D topography is interpolated from the collars while a DTM exists** (workstream A). The
  project already checks every collar elevation against a DTM, yet the geological model drew its
  ground surface by interpolating 120 collar elevations, with a 24.1 m RMSE against the true
  ground. Air and rock are split on that surface, so every block, the pit shell and the statement
  inherit the error.
- **The RPEEE pit shell ignores the repository's own GIS constraints** (workstream A). The permit,
  a protection forest where open-pit mining is prohibited, a river buffer and a neighbouring permit
  are modelled, measured in hectares and drawn on the A3 sheet, but the pit shell that limits the
  statement never saw them.
- **Interoperability stops at the mine grid's edge, and the site overstates a claim**
  (workstream B). `pgm interop` wrote drillholes, surfaces and blocks in the mine grid, but the GIS
  layers stayed in SRGI2013 / UTM 50S, the terrain was not exported, and the mine grid existed only
  as a fitted object inside the code. The landing page said that all injected defects are
  "detected" as a literal, although the blind set finds 70 % of the defects the rules were not
  written for.
- **Variogram axes and classification** (workstream C). The stock Cu model was written with its
  longest ranges in the column named "minor", two structures carried an infinite (zonal) range, and
  no package could take the models without re-deriving the axes. About 98 % of the statement was
  Indicated at about 90 m drill spacing while the first structure of the stock Cu model has ranges
  of 25 to 84 m and the kriging efficiency at typical positions is about 0.13: the spacing rule did
  not read the variogram or the efficiency.
- **One result per sample** (workstream D). A drillhole database holds re-assays, umpire checks and
  laboratory repeats; the 52 re-assay requests QA/QC raises had nowhere to go and an umpire check
  could not be stored, so the database could say what QA/QC found but not what was done about it.
- **Cartography** (workstream E). Sheets at arbitrary or unstated scales (1:7,500, 1:15,000, a QGIS
  layout at 1:10,695), one coordinate system on the face of the sheet, default fonts embedded as
  Type 3, a retired "borrow-use" term in a QGIS legend, and perspective 3D figures with a scale bar.

The target is still a blind re-review score of at least 8.5/10, measured, not asserted. Everything
stays synthetic and fictional (ADR-0003). No commercial software is used or claimed, and no new
runtime or development dependency is added without the owner's confirmation.

## 2. Workstreams

Five workstreams ran in parallel on separate branches from `main` (3857bf9). Integration
(`phase4/integration`) merges them, aligns what two of them implemented twice, regenerates every
committed artefact from one default run and updates the shared documents (ADR-0033). The ADR
numbers were reserved in pairs and are renumbered contiguously at integration.

| WS | Branch | Scope | ADRs | TDs |
|---|---|---|---|---|
| A | `phase4/topo-pit` | The DTM as the model topography; a pit shell constrained by the permit, protection forest, river buffer and neighbouring permit; the shell on the map, in the GeoPackage and in PostGIS | 0027, 0028 | TD-027, TD-028 |
| B | `phase4/interop-site` | Constraint layers and the DTM exported in the mine grid; the mine grid published as a machine-readable CRS; the site's defect claims computed from the run | 0029 | TD-029, TD-030 |
| C | `phase4/geostats-class` | Variogram axes ordered by range, a finite zonal cap and a package export; classification by first-structure range, kriging efficiency and slope | 0030 | TD-031, TD-032 |
| D | `phase4/assay-store` | Sample / dispatch / result tables with a best-value rule, re-assays and umpire checks, in the files, the GeoPackage and PostGIS | 0031 | TD-033, TD-034 |
| E | `phase4/cartography` | Standard print scales, UTM grid and DMS graticule, explicit fonts, PPKH term, vector PDFs, title block and north diagram; orthographic 3D views; the QGIS rebuild | 0032 | TD-035, TD-036 |
| | `phase4/integration` | Merges, the shared mine-grid transform and DTM grid, the regenerated run and documents | 0033 | |

## 3. Acceptance criteria

### Workstream A: topography and the constrained pit shell

| AC | Criterion |
|---|---|
| AC84 | **DTM as the model topography.** The geological model's ground surface comes from the project DTM (the synthetic DTM the pipeline already uses to check collars), sampled on a regular grid over the model extent, not from an interpolation of the collar elevations. The collar elevations stay as a check against the DTM, reported by the model step. The topography RMSE against the true ground is reported next to the earlier 24.1 m, with the change in model agreement and in the statement. Tests, written first: the modeller receives the DTM surface; blocks above the DTM are air; the block model reaches the highest DTM point. `docs/methodology.md` and `docs/limitations.md` are updated. |
| AC85 | **Pit shell constrained by GIS layers.** A constraint mask on the pit grid is built from the layers the repository already models: outside the permit; protection forest where open-pit mining is prohibited (`OPEN_PIT_PROHIBITED`); the river buffer (sempadan sungai, the spatial plan's river margin zone); the neighbouring permit. A constrained cell cannot be mined, so the shell cannot include it: in the maximum-closure problem it carries a cost larger than the value of every positive cell together, which keeps the precedence exact. The unconstrained and the constrained shells are reported side by side; the tonnes and contained metal lost are reported for each constraint alone and cumulatively in a stated order; the statement is reported inside the constrained shell. Test, written first, on a small hand-checkable grid: a forbidden cell drops out of the shell together with every cell whose slope precedence needs it. |
| AC86 | **On the map and in the database.** The outlines of both shells are drawn on the A3 permit sheet. A GeoPackage layer holds the 2D footprint of each shell (and a 3D pit-floor layer, because it is cheap), with its entries in the standards and the data dictionary. A PostGIS function reports each shell's overlap in hectares with each constraint layer, and the `postgis` CI job compares it with the Python result. |
| AC87 | **Documents.** A methodology section on the constrained RPEEE with a table of tonnes lost per constraint; the limitations say what is still not mine planning; TD-001 is updated (and TD-027/028 opened if needed); ADR-0027 records the constraint approach and ADR-0028 the DTM decision; the README carries the statement row and the line "constrained by permit, protection forest, river buffer and neighbouring IUP". Accepted ADRs are not edited. Every resource statement keeps its labels: synthetic data, illustrative, not JORC 2012 or KCMI 2017 compliant, no Competent Person. |

### Workstream B: interoperability in the mine grid and the site

| AC | Criterion |
|---|---|
| AC88 | **Constraint layers in the mine grid.** The permit boundary, the protection-forest overlay, the spatial-plan overlay, the river-margin buffer, the neighbouring IUP and the drill targets are exported in the mine grid as DXF (one named layer each, 3D polylines with Z from the DTM), GOCAD PLine, Surpac-style strings (labelled unverified) and OMF line sets. Each layer is transformed from SRGI2013 / UTM 50S through the fitted Helmert mine grid. Each format is read back by an open reader where one exists (ezdxf audit and GDAL/OGR through pyogrio for the DXF, the `omf` package for OMF) and by the repository's own reader otherwise; the coordinates, taken back through the inverse transform, equal the source within 1e-6 m. |
| AC89 | **DTM in the mine grid.** The DTM is exported as a decimated TIN (GOCAD TSurf, DXF 3DFACE, OMF surface) and as an ESRI ASCII grid with a JSON sidecar that states the mine-grid definition. The decimation (source spacing, TIN spacing, triangle count, largest and RMS vertical difference to the source DTM) is stated in the sidecar and the report. Tests read the files back and sample elevations against the source DTM. |
| AC90 | **Machine-readable mine grid.** `gis/mine_grid/` holds a WKT2 engineering CRS, a PROJ pipeline string (UTM 50S to mine grid, with the inverse), and a JSON definition with the four Helmert parameters, their standard errors, the control points and the residuals. Every JSON sidecar of the interop step (block CSV and the new sidecars) references that definition. A pyproj test shows that the pipeline reproduces the repository's Helmert transformation within 1 mm at the control points and at the collars. `docs/interoperability.md` explains how to set up the local grid in a package; vendor menu names appear only where an official page was read (URL and date), otherwise the text is generic. |
| AC91 | **Site honesty about defects.** No site template states that all injected defects are detected, and none holds a literal defect count. The landing page computes, from the outputs of the run that builds it, the injected-defect detection ("all N injected defects of K types found by rules written for those types", or the actual figure if some are missed) and the blind-set result ("blind set: D of N found (P %), F false positives"). A test fails if a template hard-codes a defect count or "all detected". The other templates were checked for literal claims that belong to the run, and those found were moved to the run's outputs. |

### Integration and review

| AC | Criterion |
|---|---|
| AC92 | **Merge, align, regenerate, one set of figures.** (a) The five branches merge with `--no-ff` into `phase4/integration` (the owner merges it into `main`); conflicts keep both sides' behaviour. (b) Where two workstreams implemented the same thing, one implementation remains, with a test: the UTM-to-mine-grid step of a surface ring and the DTM grid are shared by the constrained pit shell (A) and the mine-grid export (B). (c) ADR numbers are contiguous (0027 to 0033); the figures of an Accepted ADR are not rewritten, the current ones are recorded in ADR-0033 or `docs/methodology.md`. (d) The default run is regenerated from the merged code (`pgm synth`, `pgm all`, `pgm blind`, the site, the QGIS project) and the tracked artefacts are committed. (e) **Every figure quoted in the README, the site, the CHANGELOG, `docs/methodology.md`, `docs/limitations.md`, `docs/tech-debt.md`, `docs/data-dictionary.md` and this spec comes from that integrated default run, with no stale value left**; a value from an earlier run is kept only where the text says which run it comes from. (f) Every gate passes: ruff, format, mypy, import-linter, the full test suite with the coverage gate, `pgm all` on ci-small, `pgm standards check` with 0 violations, and green CI including the live `postgis` job with no skips. No new runtime or development dependency. |
| AC93 | **Blind re-review.** A new AI reviewer with no access to earlier reviews or build instructions scores the integrated snapshot with the same weighted rubric, and the score is reported to the owner. |

### Workstream C: variogram axes and classification

| AC | Criterion |
|---|---|
| AC94 | **Variogram axes ordered, finite and exportable.** (a) No model that `pgm estimate` writes or kriges with carries an infinite range: a direction without a resolved range (zonal) gets a stated finite cap whose reason is recorded in `docs/methodology.md` Section 7 and ADR-0030, and the fit acceptance treats it as declared, not fitted. (b) Every structure is also written in a principal form: ranges ordered major ≥ semi-major ≥ minor, each with the azimuth and plunge of its axis, and rotation angles that put the major axis on the longest range. (c) A file of the models in a form a resource geologist can type into a package: structure type, sill, the range along each axis and an explicitly stated rotation convention (sense, order of rotations, handedness). Any vendor convention named in it is checked against official documentation, with URL and retrieval date; a package whose convention could not be verified is described generically and marked unverified. (d) A test fails if any exported structure is not ordered or not finite, and a test checks that each exported form reproduces the covariance the estimate uses. (e) The estimate is re-run and the change in the variogram table, the statement and the validation is reported. |
| AC95 | **Classification by range and kriging efficiency.** (a) The rule: **Indicated** needs at least two holes in the neighbourhood, the nearest composite inside the first-structure range ellipsoid of the domain's Cu model (two thirds of the ranges for a single-structure model), and a Cu kriging efficiency and slope of regression at or above stated values; **Inferred** is every other estimated block with at least two holes and a composite within a stated maximum distance; anything else is Unclassified. (b) The ADR-0026 stock-support rule, the low-confidence cap and the class smoothing are kept. (c) The thresholds are chosen from the variogram and the kriging neighbourhood analysis, and the reasoning is written down; the true field is used only afterwards, to report the bias per class. (d) The new Indicated / Inferred split, the grade per class and the bias per class against the truth (all domains and the stock) are published in the resource and validation reports and in `docs/methodology.md`. (e) The rule is test-first, on a small grid with known kriging efficiency, distance and hole count. |
| AC96 | **Documents.** `docs/methodology.md` Sections 7 and 9 describe the axis convention, the zonal cap, the export and the new rule with its numbers; ADR-0030 records the axis convention and the classification rule; `docs/limitations.md` and `docs/tech-debt.md` (TD-031, TD-032 if needed) carry what stays open; the README rows for the statement and classification are refreshed (one line each; integration may refresh them again). Accepted ADRs from earlier phases are not edited. Every resource statement keeps its labels: synthetic data, illustrative, not JORC 2012 or KCMI 2017 compliant, no Competent Person. |

### Workstream D: normalised assay store and umpire checks

| AC | Criterion |
|---|---|
| AC97 | **Normalised assay store.** (a) The raw `assay` table is replaced by three tables: `sample` (one row per physical sample interval), `dispatch` (sample to laboratory batch, with laboratory, method and dispatch date) and `result` (one row per analysis: element, value as delivered, unit, detection limit, method, batch, certificate, result type, received and reported dates). Result types are `original`, `reassay`, `umpire` and `duplicate`. (b) A documented **priority rule** picks the best value per sample and element: an accepted re-assay beats the original, an umpire or duplicate result is never chosen, a quarantined, sentinel or missing result is never chosen. It is one pure function in the domain, and `v_best_value` in PostGIS states the same rule. (c) **Same values downstream:** a test shows that compositing receives the same assay values as before for every sample without a re-assay. (d) **Re-assays:** the generator writes a re-assay result for every sample on the QA/QC re-assay request list and for no other, with values within the laboratory's precision (pulp HARD p90 within the pulp limit); the best-value rule uses them; the number of samples that change value and by how much is measured and written to `outputs/curation/reassay_effect.csv` and the curation report. (e) The domain model, repository, curation, QA/QC, GeoPackage layers (`dh_sample_tbl`, `dh_dispatch_tbl`, `dh_result_tbl`; `dh_assay_tbl` stays as the flat best-value export with the source of each value) and standards all follow the model. (f) PostGIS has the three tables with primary keys, foreign keys, CHECK constraints and an exclusion constraint on sample intervals, the `v_best_value` view and a wide `v_assay` view; the constraint-parity test covers the new tables. (g) The validator checks the store: a result without a dispatch, a dispatch without a sample, an element or unit mismatch, a re-assay or umpire result without an original. |
| AC98 | **Umpire checks.** (a) The generator sends a stated fraction of pulps (default 5 %), stratified by Cu grade, to a second laboratory with its own small bias and precision (configuration keys, with the values stated); samples already on the re-assay list are not sent. (b) An umpire analysis reports, per element: the paired count, the mean bias with its 95 % confidence interval (Student t), a reduced-major-axis regression (slope and intercept with their intervals), the HARD percentiles (p50, p90, p95), and a pass or fail against stated limits (bias, HARD p90, RMA slope). Pairs use accepted originals only (failed-batch originals are excluded and counted). (c) It is tested on seeded pairs whose bias and precision are known: the interval contains the true bias, the slope matches, a biased set fails, an unbiased one passes. (d) A chart per element and a short section in the QA/QC report show the result. (e) An umpire result never replaces an original in the best value; the rule is stated and tested, and no override rule exists (adding one needs an ADR). |
| AC99 | **Documents and PostGIS.** (a) The data dictionary, data standards, data quality document, methodology data section, limitations and tech-debt are updated; TD-033 and TD-034 are recorded. (b) ADR-0031 records the normalised model and the priority rule. (c) The README says: "sample / dispatch / result with a best-value rule; umpire checks". (d) The live PostGIS job loads the new tables and tests the `v_best_value` view against the Python result (exact set of chosen result ids, values within 1e-9), and the new constraints are exercised. (e) The CI run on the branch is green, including `postgis`. |

Design in brief (detail and trade-offs in ADR-0031):

- `sample (sample_id PK, hole_id, from_m, to_m, sample_status)`; sample intervals of a hole do not
  overlap.
- `dispatch (sample_id, batch_id) PK, laboratory, lab_method, dispatched_on`; a sample can be sent
  more than once (routine, re-assay, umpire), each to a different batch.
- `result (result_id PK, sample_id, batch_id, element, value, unit, detection_limit, method,
  certificate_no, result_type, received_on, reported_on)`; `(sample_id, batch_id)` references
  `dispatch`; a sample has at most one `original` result per element.
- Priority (highest first): accepted re-assay, latest reported; then the original. Umpire and
  duplicate results are for checks, never for estimation. A result is accepted when its value is
  usable (`ok` or `below_detection`) and its batch is not quarantined by the failed-batch policy.
- QC inserts (CRMs, blanks, field, coarse and pulp duplicates) stay in `qc` (TD-033).

### Workstream E: cartographic standards

Each sub-criterion of AC100 is checked by a test unless it says "by inspection".

| AC | Criterion |
|---|---|
| AC100a | **Standard scale.** A sheet is drawn at a denominator from the standard list `1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000` (1-2-5 series and 1:2,500 and 1:25,000), the smallest one at which the extent fits. The scale is printed as a ratio ("1:10,000") in the title block, with the scale bar and a statement of its length on paper. The bar is a round number of metres, and its length on A3 in millimetres times the denominator equals that number of metres. The frame's physical size at that denominator matches the axes limits (the sheet is true to scale at A3). The QGIS permit layout is set to a standard scale, the atlas uses predefined standard scales, and no layout is left at an arbitrary scale. |
| AC100b | **Two coordinate systems.** Each sheet shows projected grid lines and labels in SRGI2013 / UTM zone 50S metres, at an interval that follows the scale (about 4 to 5 cm on paper), and a geographic graticule in degrees, minutes and seconds (labels match `D°MM'SS"H`), both labelled. A grid note names the CRS (EPSG:9490), the datum (SRGI2013, ITRF2008 epoch 2012.0), the projection (Transverse Mercator, zone 50S, central meridian 117 deg E) and the graticule CRS. The QGIS layouts carry both grids, the geographic one annotated in DMS. |
| AC100c | **Fonts.** The matplotlib sheets set DejaVu Sans (text) and DejaVu Sans Mono (tables) explicitly, both shipped with matplotlib and so available offline, with no generic family in the list. The PDF embeds them as TrueType subsets and contains no Type 3 font and no other font. The QGIS layouts set the same family explicitly, register it from the matplotlib that ships inside the QGIS Python (no system font is assumed), and the README states what QGIS substitutes where the family is missing. The embedding of the committed QGIS PDF is checked too. |
| AC100d | **Current terms.** Every legend, label and note on the sheets and in the QGIS project says PPKH (Persetujuan Penggunaan Kawasan Hutan, forest-area use approval) and never "borrow-use", "pinjam pakai" or "IPPKH" as a current instrument. The sheet legend spells the abbreviation out once. Source: ADR-0020 and `docs/indonesian-data-sources.md` (PP 23/2021 Pasal 1 angka 32 and Pasal 94(1); Pasal 301 huruf c revokes PP 24/2010, the regulation of the former borrow-use permit). |
| AC100e | **Output.** The vector PDF is the primary output: A3 (1190.55 x 841.89 pt), deterministic (no creation date) and committed with the small PNG preview in `docs/figures/`. The full-size PNG (default 200 dpi at A3, written to `outputs/maps/`, not committed) is print-adequate. File sizes are stated in the ADR. The QGIS renders gain a PDF of the permit layout next to the atlas PDF. |
| AC100f | **Title block and furniture.** Each sheet carries a title block with project, sheet title, scale, CRS, date, data source and "SYNTHETIC DATA, FICTIONAL LOCATION"; a north diagram with grid north, true north and magnetic north (and mine north) using the convergence and declination the pipeline already computes (`docs/geodesy.md`), with the model and date; a legend; and a locator inset. The QGIS layouts carry the same items except the locator inset, which they never had and which this workstream does not add (TD-035). The pipeline writes the orientation values next to the maps so that the QGIS script reads them instead of repeating them. |
| AC101a | **Orthographic figures.** Every static 3D figure is also written as an orthographic (parallel-projection) view, `<name>_ortho.png`. Its scale bar is drawn in the image plane, so its length on the image is exact: bar length in metres divided by the metres per pixel of the parallel scale. A test fixes the camera and checks the bar's length and that it is perpendicular to the viewing direction. |
| AC101b | **Honest foreshortening.** An orthographic oblique view foreshortens each axis differently. The figure states the foreshortening factor of X, Y and Z (the length on the image of a unit vector, from the camera), and a test checks known values (a plan view gives 1, 1, 0). |
| AC101c | **Perspective views are labelled.** The perspective figures stay, with the caption "perspective, scale indicative". All 3D figures keep the mine-grid axes, a scale bar and the north arrow. |
| AC102a | **Rebuild.** `gis/qgis/porphyry_geomodel.qgz`, its renders and the atlas PDF are rebuilt headless with QGIS 4.2.3 (`QT_QPA_PLATFORM=offscreen`, no GUI) from the default run, and committed. |
| AC102b | **QGIS layouts follow AC100.** Standard scale, DMS graticule beside the UTM grid, explicit font, PPKH term, title block with scale ratio, CRS note, source, date and the disclaimer, and the north diagram. |
| AC102c | **Test.** The stdlib test of the `.qgz` checks the new items by their ids, the standard scale of the permit layout, the predefined scales, the two grids, the font family, and that no label says "borrow-use". |
| AC102d | **Documents.** ADR-0032 records the cartographic standards (scales, grids, fonts, terms, output format, orthographic views); TD-035 and TD-036 record what stays open; README map rows, `docs/geodesy.md` Section 10, `docs/limitations.md`, `gis/qgis/README.md` and the changelog are updated. |

## 4. Out of scope

Same as spec 004: real or proprietary data, validation in licensed commercial software, mine
scheduling, and any claim of software proficiency. In particular:

- The constrained shell remains a test of reasonable prospects, not mine planning: no pushbacks, no
  schedule, no discounting, no geotechnical design of the walls against a constraint boundary.
- Opening any exported file in Leapfrog, Datamine, Surpac, Micromine, Isatis or GOCAD/SKUA (no
  licence; TD-008): the exports are checked by open readers and against documentation only.
- Locally varying anisotropy (TD-022), a trend model for the halo or the deep stock (TD-006,
  TD-023), conditional simulation (TD-002) and a Measured class.
- Laboratory information system formats, an arbitration rule for umpire disagreement, and moving
  the QC inserts into the `result` table (TD-033).
- A cartographic style guide for real regulatory submissions (the sheets illustrate method), the
  web viewer's camera, and any claim that a sheet meets a real agency's format.

## 5. Status at integration (2026-12-11)

Figures from the integrated default run on `phase4/integration` (`pgm synth`, `pgm all`, `pgm blind`,
`pgm site` and the QGIS build on aa8b3ac; the later commits change documents, the QGIS build script
and the wording of the site only). `data/raw` was regenerated and is byte-identical.

| AC | Status | Evidence or open point |
|---|---|---|
| AC84 | Met | The model ground is the DTM (ADR-0028): 0.60 m RMSE from the true ground (24.1 m on the collar spline of phase 3); the collars check it (mean +0.05 m, RMS 0.78 m); lithology 97.27 % against the logs, 98.33 % against the truth; stock F1 0.849 |
| AC85 | Met | Statement inside the shell constrained by permit, protection forest, river buffer and neighbouring IUP: 31 Mt at 0.22 % Cu and 0.23 g/t Au; unconstrained 59 Mt at 0.25 % Cu; the river buffer is the only constraint that binds (28 Mt, 78 kt Cu); losses alone and cumulatively in `pit_constraint_losses.csv` (ADR-0027) |
| AC86 | Met | `bm_pit_shell_pl` and `bm_pit_floor_pl3d` in the GeoPackage (43 layers, 0 violations); both outlines on the A3 permit sheet and in the QGIS permit theme (b77b8a8); `pit_shell_overlap` tested in the live PostGIS job |
| AC87 | Met | Methodology Sections 5 and 9, limitations, TD-027 and TD-028, ADR-0027 and ADR-0028, README rows |
| AC88 | Met | Six constraint layers in the mine grid as DXF, OMF, GOCAD PLine and Surpac strings, read back within 6.5e-7 m (0 m for DXF and OMF), draped on the exported DTM; the ring transform is the one the pit shell uses, tested within the 0.1 mm the GeoPackage stores (ADR-0033); GOCAD PLine and Surpac unverified (TD-029) |
| AC89 | Met | ASCII grid of the model's `TopographyGrid` on the same lattice (533 x 381 nodes at 10 m) and a TIN of every fourth node (1.62 m largest difference, RMS 0.48 m) |
| AC90 | Met | `gis/mine_grid/` (JSON, WKT2, PROJ pipeline), referenced by every interop sidecar; the pyproj test holds within 1 mm |
| AC91 | Met | The site computes its defect claims from the run (53 of 53 by their rules; blind set 61 of 87, 70 %, 0 false positives); no hard-coded count; the blind note now says "some" types lack a rule (8 of 23) |
| AC92 | Met | (a) `--no-ff` merges f0cae4e (D), 614ca61 (A), 6ccd9e6 (C), 846ceb7 (B), 42723c8 (E). (b) d99fe4e shares `ring_to_mine_grid` and `TopographyGrid` between the pit shell and the export, with alignment tests. (c) aa8b3ac renumbers ADR-0030 to ADR-0032; ADR-0033 records the current figures. (d) b77b8a8 commits the regenerated artefacts. (e) ef6eea3, a587833 and this commit bring every document to the run; earlier-run values name their run. (f) Local gates on the final commit: ruff and ruff format clean (466 files), mypy no issues (120 source files), import-linter 3 contracts kept, the full suite 1,133 passed and 2 skipped (the PostGIS modules, which need the live database of CI), coverage 97 % on domain and application (gate 85 %), `pgm all` on ci-small exit 0, `pgm standards check` 43 layers and 0 violations. CI (`ci.yml`, quality, tests and the live `postgis` job with no skips) runs on the pushed branch. No dependency added or removed |
| AC93 | Pending | The blind AI re-review of the integrated snapshot has not been run; the score goes to the owner |
| AC94 | Met | `variogram_models.csv` gives ordered ranges with trend / plunge per axis (stock Cu 84 / 67 / 25 m); `variogram_export.csv` in Datamine fields; zonal cap 10 km; Leapfrog Edge and Isatis unverified (TD-031) |
| AC95 | Met | Indicated 28 Mt at 0.21 % Cu, Inferred 2.8 Mt at 0.36 % Cu in the statement; Inferred is all stock with kriging efficiency 0.13 (Indicated 0.60); bias against the truth stock Indicated +2 %, Inferred +7 % (ADR-0030, TD-032) |
| AC96 | Met | Methodology Sections 7 and 9, ADR-0030, limitations, TD-031 and TD-032, README statement and classification rows; every statement keeps its labels |
| AC97 | Met | `sample`, `dispatch`, `result` tables with the best-value rule in `domain/assay_store`; 52 re-assays returned and used by curation; PostGIS views `v_best_value` and `v_assay` tested live (ADR-0031) |
| AC98 | Met | Umpire Cu +1.6 % [+1.4, +1.8], Au -2.1 % [-2.4, -1.8], RMA slopes 1.015 and 0.975, HARD p90 3.1 % and 4.3 %: inside the assumed limits (TD-034) |
| AC99 | Met | Data dictionary, data standards, data quality, methodology, limitations, TD-033 and TD-034, ADR-0031 |
| AC100a | Met | Permit sheet at 1:10,000, drill plan and targets at standard scales with a round scale bar |
| AC100b | Met | UTM grid lines beside a DMS graticule with a grid note on every sheet |
| AC100c | Met | DejaVu Sans set explicitly and embedded as TrueType |
| AC100d | Met | PPKH spelled out; "borrow-use" removed |
| AC100e | Met | Vector PDF per sheet in `docs/figures/`, deterministic, beside the preview |
| AC100f | Met | Title block, north diagram and data source on every sheet |
| AC101a | Met | `*_ortho.png` for every static 3D figure |
| AC101b | Met | Image-plane scale bar with the foreshortening of each axis stated (TD-036) |
| AC101c | Met | Perspective figures captioned "perspective, scale indicative" |
| AC102a | Met | QGIS project rebuilt headless with QGIS 4.2.3 on the integrated run, with the pit-shell layer (b77b8a8) |
| AC102b | Met | QGIS layouts at standard scales with UTM grid, DMS graticule and title block |
| AC102c | Met | `tests/unit/infrastructure/test_qgis_project_files.py`: 23 passed, including the pit-shell categories in the permit theme |
| AC102d | Met | ADR-0032, TD-035 (with the unused `matplotlib-scalebar`) and TD-036 |
