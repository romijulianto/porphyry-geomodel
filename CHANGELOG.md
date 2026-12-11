# Changelog

All notable changes are listed here. The project follows Semantic Versioning and the format of
Keep a Changelog. All data are synthetic and the location is fictional.

## [Unreleased]

### Phase 4: third-review remediation (spec 005, AC84-AC102)

Five workstreams (A topography and a constrained pit shell, B mine-grid deliverables and honest site
claims, C variogram axes and classification, D normalised assay store and umpire checks, E
cartographic standards), merged on `phase4/integration` and made to work together under ADR-0033.
Every number below and in the documents comes from the integrated default run of 2026-12-11. All
data remain synthetic, the location is fictional, and the resource statement remains illustrative:
not JORC 2012 or KCMI 2017 compliant, no Competent Person.

#### Added

- **Pit shells in the GIS (A, AC86).** `bm_pit_shell_pl` (plan footprints with their geodesic
  overlap with every constraint layer) and `bm_pit_floor_pl3d` (stepped 3D floor, not loaded into
  PostGIS); both outlines on the A3 permit sheet and in the QGIS permit theme; PostGIS function
  `pit_shell_overlap` and view `v_pit_shell_overlap`, tested live against the pipeline on stand-in
  shells; standards and data dictionary entries.
- **Constraint layers in the mine grid (B, AC88).** `pgm minegrid` exports the permit, forest-area
  and spatial-plan overlays, the river-margin buffer, the neighbouring permit and the drill
  targets, transformed from SRGI2013 / UTM 50S through the fitted Helmert grid and draped on the
  exported DTM, as DXF (named layers), OMF, GOCAD PLine and Surpac-style strings. Read back within
  1e-6 m (6.5e-7 m in the text formats); GOCAD PLine and the Surpac layout are unverified
  (ADR-0029, TD-029).
- **DTM in the mine grid (B, AC89).** Decimated TIN (TSurf, DXF 3DFACE, OMF) and an ASCII grid with
  a JSON sidecar; the decimation is stated and tested against the source (every fourth node,
  1.62 m largest difference, RMS 0.48 m).
- **Machine-readable mine grid (B, AC90).** `gis/mine_grid/` holds `mine_grid.json` (parameters,
  standard errors, control points, residuals), a WKT2 engineering CRS and a PROJ pipeline; every
  interop sidecar references it. A pyproj test reproduces the transformation within 1 mm at the
  control points and the collars. Setup notes for Micromine, Datamine Studio EM and Leapfrog Geo
  are taken from official pages read on 2026-12-11; Surpac is unverified.
- **Principal form of every variogram structure (C, AC94, ADR-0030).** `variogram_models.csv`
  lists ranges ordered major >= semi-major >= minor with the trend / plunge of each axis, the
  structure's own azimuth / plunge / rotation and the dip, dip azimuth and pitch of its plane; the
  fitting frame stays in `frame_*` columns. The stock Cu model reads 84 / 67 / 25 m (major
  vertical) where it read 67 / 25 / 84 m.
- **Package export (C, AC94).** `variogram_export.csv` / `.md` write each model in the fields of a
  Datamine variogram model file (VANGLE1-3, VAXIS 3, 1, 2, NUGGET, STn, STnPAR1-4), one rotation
  per model on the dominant structure's axes, with the convention checked against the Datamine
  help (URLs and date in the file); Leapfrog Edge (pitch reference) and Isatis are described
  generically and marked unverified (TD-031).
- **Classification evidence per block (C, AC95).** `cu_ke` (kriging efficiency), `nearest_m` and
  `range_ratio` in the block model; mean efficiency and nearest distance per class in the report.
- **Assay store (D, AC97, ADR-0031).** The raw `assay` table is replaced by `sample`, `dispatch`
  and `result` (one row per analysis, with unit, detection limit, method, batch, certificate,
  result type `original`, `reassay`, `umpire` or `duplicate`, received and reported dates). One
  pure function, `domain/assay_store.best_values`, applies the priority rule (an accepted re-assay
  beats the original; an umpire or duplicate result is never chosen; a quarantined, sentinel or
  missing result is never chosen). The generator returns a re-assay for each of the 52 requests
  QA/QC raises on the default run and for no other sample; curation uses them (the failed batch is
  no longer quarantined where it was re-assayed) and writes `reassay_effect.csv`; validator rules
  check the store; the GeoPackage publishes `dh_sample_tbl`, `dh_dispatch_tbl` and
  `dh_result_tbl` and keeps `dh_assay_tbl` as the flat best-value export (with `cu_source` and
  `au_source`); PostGIS holds the three tables with keys, foreign keys, CHECK lists and an
  exclusion constraint on sample intervals, and the views `v_best_value` and `v_assay`.
- **Umpire check (D, AC98).** About 5 % of the pulps, stratified by grade, go to a second
  laboratory; `pgm qaqc` reports the mean relative difference with a Student-t interval, a reduced
  major axis regression and HARD percentiles against assumed limits, with a chart per element and a
  section in `qaqc_actions.md`. Config keys `synth.qaqc.umpire.*` and `qaqc.umpire_*`.
- **Cartography (E, AC100-AC102, ADR-0032).** Orthographic (parallel-projection) versions of the 3D
  figures (`*_ortho.png`) with an image-plane scale bar and the foreshortening of each axis stated;
  the perspective figures are captioned "perspective, scale indicative". A deterministic vector PDF
  per sheet in `docs/figures/` beside the preview.
- **Integration (AC92, ADR-0033).** One function, `ring_to_mine_grid`, takes a surface ring into
  the mine grid for both the pit-shell constraints and the constraint export, and a test checks
  that every ring that limits the shell is one exported feature, vertex for vertex, within the
  0.1 mm the GeoPackage stores. The DTM export samples the model's `TopographyGrid` on the same
  lattice (tested), the constraint layers are draped on the exported grid (checked end to end
  against the ASCII grid read back), and the pit constraint reads the river-buffer codes of the
  export (`gis.mine_grid.river_buffer_codes`). ADR-0027 to ADR-0033; TD-027 to TD-036.

#### Changed

- **The ground surface of the geological model is the project DTM (A, AC84, ADR-0028).**
  `pgm model` samples the DTM on a 10 m grid over the model extent (`modelling.model.topography:
  dtm`, `modelling.model.dtm_spacing_m`); the collars check it (collar RL minus DTM: mean +0.05 m,
  RMS 0.78 m) instead of drawing it. The block model reaches the highest DTM node.
- **The statement is reported inside a pit shell constrained by the permit, protection forest,
  river buffer and neighbouring IUP (A, AC85, ADR-0027)**, with the unconstrained shell and the
  loss to each constraint, alone and cumulatively, beside it (`estimation.resource.pit.constraints`;
  section 1.3 of `resource_report.md`, `pit_shells.csv`, `pit_constraint_losses.csv`,
  `pit_shells.npz`).
- **Zonal ranges are finite (C, AC94).** A zonal axis carries the declared cap
  `estimation.variography.zonal_range_m` = 10,000 m (4.5 % below a true zonal model at the 300 m
  search reach), not `inf`, and is not tested against the range bound.
- **Classification by first-structure range and kriging efficiency (C, AC95, ADR-0030).**
  Indicated: two holes, nearest composite inside the domain's first-structure Cu ellipsoid (2/3 of
  a single structure), Cu kriging efficiency >= 0.30 and slope >= 0.60; Inferred: two holes and a
  composite within 90 m; thresholds from the variograms and the KNA, not the truth. The ADR-0026
  support rule, the low-confidence cap and the smoothing are kept. The settings keys
  `indicated_max_distance_m`, `inferred_max_distance_m` and `measured_max_distance_m` are replaced
  (an old key is refused); see `configs/default.yaml`.
- **Data path (D).** `data/raw/assay.csv` is gone: `sample.csv`, `dispatch.csv` and `result.csv`
  replace it, and `qc.csv` holds the two CRM inserts of each re-assay batch (5,065 QC inserts). The
  `pgm synth` writer removes a stale `assay.csv`. Curation rules `quarantine_failed_batch` and
  `flag_blank_adjacent` become `failed_batch_reassayed` and `blank_adjacent_reassayed` (closed
  queries) where the samples were re-assayed in full.
- **Sheets (E, AC100-AC101, ADR-0032).** A3 sheets at a standard print scale (the permit sheet
  moves from 1:20,000 to 1:10,000), a round scale bar with its paper length, UTM grid lines beside a
  DMS graticule, a grid note naming the CRS, datum and projection, a title block with data source,
  DejaVu Sans set explicitly and embedded as TrueType, PPKH spelled out in the legend. The
  full-size PNG default is 200 dpi. The QGIS project is rebuilt the same way (standard scales, the
  atlas pages stepping through them, UTM grid and DMS graticule, title block, north diagram,
  permit layout PDF, "borrow-use" removed from the forest legend) and gains the pit-shell layer.
  `matplotlib-scalebar` is no longer imported; it stays in `pyproject.toml` (TD-035).
- **Honest site claims (B, AC91).** The home page computes "all N injected defects of K types found
  by rules written for those types" and "blind set: D of N found (P %), F false positives" from the
  run's outputs instead of a fixed sentence; a test rejects a hard-coded defect count or "all
  detected". `blind_recall.json` records its configuration; the Pages workflow runs `pgm blind`.
- **Integration (ADR-0033).** `gis.mine_grid.dtm_spacing_m` defaults to null (the model's
  `modelling.model.dtm_spacing_m`); `DtmGrid` is removed. The phase-4 ADRs are renumbered
  contiguously (0031 to 0030, 0033 to 0031, 0035 to 0032).

#### Fixed

- Swath slices now reach past the last block: a block exactly on the upper slice edge was dropped.
- The report no longer blames projection below the drilling for an Inferred grade above Indicated
  when the Inferred blocks are not below it; it names the low kriging efficiency the profiles show.

#### Results (integrated default run)

- Model: topography RMSE against the true ground 0.60 m (24.1 m on the collar spline of phase 3);
  lithology agreement 97.27 % with the logs (96.51 % held out) and 98.33 % with the truth; stock F1
  0.849.
- Statement: Indicated 28 Mt at 0.21 % Cu and 0.22 g/t Au, Inferred 2.8 Mt at 0.36 % Cu and
  0.33 g/t Au; total 31 Mt at 0.22 % Cu and 0.23 g/t Au (68 kt Cu, 230 koz Au), CuEq 0.37 %, NSR
  US$26/t, inside the constrained shell (150 Mt in the ground, strip ratio 3.9). Without the
  constraints the shell would report 59 Mt at 0.25 % Cu from 340 Mt (strip ratio 4.7); the river
  buffer, an illustrative 90 m band, is the only constraint that binds (28 Mt reported, 78 kt Cu,
  240 koz Au). Phase 3 reported 57 Mt (56 Mt Indicated, 1.4 Mt Inferred at 0.18 % Cu) in an
  unconstrained shell on the collar ground.
- Inferred grades above Indicated: it is all stock between the holes, as close to a composite as
  Indicated (28 m against 23 m) but with a kriging efficiency of 0.13 against 0.60. Bias against
  the truth (Cu): stock Indicated +2 %, Inferred +7 % (+3 % and +33 % in phase 3); all domains
  +3 % and +4 %.
- Validation against the truth: Cu RMSE OK 0.0454, NN 0.0670, IDW 0.0460 (all domains); every main
  domain passes the 5 % mean gate (within 4.4 %).
- QA/QC: 52 re-assays returned; umpire Cu +1.6 % [+1.4, +1.8], Au -2.1 % [-2.4, -1.8], RMA slopes
  1.015 and 0.975, HARD p90 3.1 % and 4.3 %, inside the assumed limits.
- Targeting: AUC 0.983, 95 % block-bootstrap interval 0.969 to 0.996, on 18 positive cells.
- Blind defect set: 61 of 87 found (70 %), 0 false positives; the generator's 53 defects of 13 types
  are all found by the rules written for them.
- GIS: 43 layers checked, 0 data-standard violations; 1,133 tests pass locally (2 PostGIS modules skip without the database; CI runs them live), coverage 97 % on domain and application.

#### Known limitations

- The Inferred stock blocks remain 7 % above the truth and the stock as a whole 20 % (TD-023,
  TD-007).
- The land-status constraints are a screening, not a design (TD-027); the DTM is synthetic
  (TD-028); the GOCAD PLine and Surpac layouts are unverified and no export was opened in licensed
  software (TD-029).
- The blind set misses 7 defect types for which no rule exists (TD-018).
- The blind AI re-review of spec 005 (AC93) is pending.

### Disclosure

- README: a "How this was built" section states that the repository was developed with AI coding
  assistants under the author's direction, and that the blind reviews behind specs 003 and 004 came
  from an AI reviewer, not a human geologist. Specs 003 and 004 now say so too.

### Phase 3: second-review remediation (spec 004, AC57-AC82)

Four workstreams (WS-D database, WS-E geodesy and data path, WS-F resource geology, WS-G GIS
deliverables), merged on `main` and made to work together under ADR-0026. Every number below and
in the documents comes from the integrated default run of 2026-12-11. All data remain synthetic,
the location is fictional, and the resource statement remains illustrative: not JORC 2012 or
KCMI 2017 compliant, no Competent Person.

#### Added

- **Database (WS-D, AC57-AC63, ADR-0018, ADR-0019).** PostGIS views and functions for permit
  overlap in hectares on the geography type, collars outside the permit, composites near the
  modelled stock (against the stock TIN `geol_stock_tin_pl3d`) and QC failures by batch; CRM, QC,
  query-register, extract and extract-table tables; `geodb_reader` and `geodb_editor` roles and an
  audit trigger; `std_*` code tables with CHECK constraints, five exclusion constraints and assay
  detection-limit, unit and laboratory columns. The loader loads or skips every GeoPackage layer by
  name. Plausibility rules for surveys, assays, dates, cores and the permit (`validation.*`), and an
  independent blind defect injector, `pgm blind`.
- **Delivered survey data (WS-E, AC64-AC68, ADR-0020, ADR-0021).** `collar.csv` now holds the
  surveyor's SRGI2013 / UTM 50S fix, ellipsoidal height, epoch, method and accuracies; the mine grid
  (fitted Helmert) and the RL (h - N) are derived on load. `survey.csv` holds readings in the
  instrument's own north with the instrument, the north reference and the magnetic field; the
  azimuth chain converts them on load and curation interpolates the azimuths of magnetite-disturbed
  stations (44 queries). Ground magnetics are forward-modelled in the WMM-2025 field of the site.
  New `docs/indonesian-data-sources.md`.
- **Resource geology (WS-F, AC69-AC76, ADR-0022 to ADR-0024).** No grade more than 45 m below the
  drilling of a domain and depth bands in the statement; the proximal halo split at 90 m; the
  variogram orientation chosen by leave-one-hole-out cross-validation; copper recovery per block
  from sequential copper and an NSR grade-tonnage curve; the fault interpreted from the data with a
  sensitivity analysis; a stock F1 gate (0.80 default, 0.48 ci-small); typical-position
  neighbourhood analysis; a realistic copper nugget in the generator.
- **GIS deliverables (WS-G, AC77-AC81, ADR-0025).** A QGIS 4.2.3 project built headless with
  PyQGIS (A3 permit layout, target atlas, renders) and a Processing model whose overlap matches the
  pipeline table to 0.0005 ha; vendor-checked dip signs per export profile (6 formats plus 4
  drillhole header profiles); scale bar, north arrow, mine-grid axes and log grade classes on the
  3D figures; soil gridded alone, rock chips posted, and the AUC with a seeded bootstrap interval
  and its positive-cell count.
- **Integration (AC82, ADR-0026).** Stock blocks with no stock composite within 45 m (half the
  90 m drill spacing) keep their grade but carry no class: the Inferred stock bias against the
  truth falls from +57 % to +33 % and Inferred no longer grades above Indicated (TD-023 stays open
  for the rest). The notebook pages and the dependency-free viewer name the run they show.

#### Changed

- The collar layer is `dh_collar_pt3d` (Point Z, orthometric elevation in Z); the validator, the
  blind injector, the register, the code tables, the QGIS project and the PostGIS schema read the
  delivered schema. The protection-forest overlay is `OPEN_PIT_PROHIBITED`, not "no mining".
- The PostGIS stock TIN comes from the geological model with the interpreted fault (the CI PostGIS
  job loads a stand-in dome).
- GitHub Pages builds from `configs/default.yaml` (`configs/pages.yaml` removed; 90-minute
  timeout); actions are pinned to commit SHAs and the executed notebooks are published.
- Datamine dip is written positive down; Micromine and Leapfrog negative down; Surpac unverified.

#### Results (integrated default run)

- Statement: Indicated 56 Mt at 0.25 % Cu and 0.25 g/t Au, Inferred 1.4 Mt at 0.18 % Cu and
  0.17 g/t Au; total 57 Mt, CuEq 0.41 %, NSR US$29/t.
- Model: lithology agreement 97.35 % with the logs (96.54 % held out) and 98.41 % with the truth;
  stock F1 0.849.
- Validation against the truth: Cu RMSE OK 0.0454, NN 0.0669, IDW 0.0459 (all domains); every
  domain passes the 5 % mean gate.
- Targeting: AUC 0.983, 95 % block-bootstrap interval 0.969 to 0.996, on 18 positive cells.
- Blind defect set: 61 of 87 found (70 %), 0 false positives.
- ID74: 29.96 m in the CRS report is a grid shift and 29.04 m in the geodesy table a datum shift;
  both are now labelled as such.

#### Known limitations

- The Inferred stock blocks remain 33 % above the truth (TD-023); the stock as a whole is 20 %
  above it (TD-007).
- The blind set misses 7 defect types for which no rule exists (TD-018).
- The blind AI re-review of spec 004 (AC83) on 5df2f32 scored 7/10 (weighted 7.9), below the 8.5 target.

### Phase 2: review remediation (spec 003, AC25-AC56)

Three workstreams, integrated on `main` with ADR-0017. Every number in the documents comes from the
default run after the integration. All data remain synthetic and the resource statement remains
illustrative: not JORC 2012 or KCMI 2017 compliant, no Competent Person.

#### Added

- **Geostatistics and reporting (WS-A, AC25-AC33, ADR-0008 to ADR-0010).** Evidence-based top-cut
  from the log-probability plot and a decile check; composite-length rationale and sliver
  exclusion; downhole nugget, never below the duplicate measurement error; standardised
  variograms oriented by direction fans with written acceptance criteria and a geological
  orientation fallback; unfolding of the thin weathering sheets; kriging neighbourhood analysis
  that chooses the parent cell (20 x 20 x 10 m on the default data) with 10 m sub-blocks; contact
  analysis that chooses a hard or soft POR/HALO boundary; validation at parent-block support and
  leave-one-hole-out cross-validation; class smoothing; an illustrative maximum-flow pit shell
  behind a `ClosureSolver` port (scipy only) and an NSR cut-off statement per metallurgical
  domain (`resource_statement.csv`). TD-001 is resolved for the RPEEE test only.
- **GIS and Indonesian CRS (WS-B, AC34-AC44, ADR-0011 to ADR-0013).** SRGI2013 / UTM 50S
  (EPSG:9490) as the project CRS, superseding the WGS 84 choice of ADR-0004; orthometric heights
  above EGM2008 from a committed grid crop and the `STD-VDATUM` rule; a mine grid fitted to control
  points by a 2D Helmert transformation; the azimuth chain from instrument to mine grid; legacy
  datums with their PROJ operations; a WIUP-style permit with synthetic overlays and
  `permit_overlap_tbl`; low-latitude magnetics with analytic-signal evidence; targeting
  validation with layer ablation, a success-rate curve and blocked spatial cross-validation.
  `schema.sql` registers EPSG:9490 in `spatial_ref_sys` when the PostGIS build lacks it.
- **Data realism, curation and QA/QC (WS-C, AC45-AC53, ADR-0014 to ADR-0016).** The generator adds
  contact-bound grade, a late low-grade phase (`PO2`), a breccia (`BRX`), one normal fault,
  logging errors near contacts, alteration zoning, 204 m of relief, a thin patchy supergene
  blanket, RC pre-collars and alteration, recovery and RQD, density, sequential Cu and
  multi-element tables, with laboratory metadata. Curation is a query register with owners and a
  frozen, versioned extract (`extract_manifest.json`). QA/QC acts: failed batches are quarantined,
  re-assays requested, duplicates assessed by type. Contact picks ignore runs under
  `pick_min_run_m`. Classification is capped at Inferred within 70 m of the holes without a
  downhole survey. Block CSV files get a JSON sidecar.
- **Integration (ADR-0017).** Tonnage uses the mean measured dry bulk density per estimation domain
  from the curated density table, with the assumed density kept for a domain with fewer than 30
  measurements; the report states which applies. A sparse thin domain borrows the variogram model
  of the best-drilled thin domain in its own unfolded frame, with its sill rescaled, and
  `variogram_models.csv` says whose test the model passed. A soft boundary that would share no
  sample is reported as hard. The low-confidence class cap is applied after smoothing.

#### Changed

- The default dataset was regenerated: 120 holes, 28,905 assay samples (and 47 intervals not
  sampled), 5,061 QC inserts. Curation
  now keeps every hole (0 excluded) and logs 59 queries.
- The site headlines the illustrative statement inside the pit shell (rounded to two significant
  figures) instead of the unconstrained cut-off table.
- No Surpac DTM is written any more: its layout could not be confirmed from an official source.
  Surfaces go out as `.str` strings plus the repository's own `.tri` triangle table.
- Configuration: `gis.crs.utm_e0` / `utm_n0` replaced by `control_points`; new `vertical`,
  `azimuth`, `permit.vertices_dms`, `overlays`, `targeting.magnetic_evidence` and the targeting
  validation keys; `modelling.curation.elevation_neighbours` replaced by `elevation_threshold_m`
  and `extract_version`; new `modelling.model.pick_min_run_m`.

#### Known limitations

- The supergene blanket misses the 5 % mean gate on the default data (TD-017); the stock estimate
  is still about 19 % above the truth because the modelled stock is too large (TD-007). Each
  workstream's open items are in `docs/limitations.md` and `docs/tech-debt.md` (TD-011 to TD-017).

### Fixed

- **The fictional prospect was in the sea, not inland.** The earlier claim (commit 4c4ba00) that the
  reference point (UTM 50S 520000 / 9830000, about 117.18 E, 1.54 S) was "an inland forest area" was
  wrong: it lies in the Makassar Strait. The reference point is now UTM 50S 270000 / 9780000 (about
  114.93 E, 1.99 S), on land in the interior of Central Kalimantan, about 150 km from the nearest coast and
  over 200 km from Balikpapan, Samarinda and the IKN/Nusantara area, with no protected area within 5 km
  (OSM). A
  test (`tests/integration/gis/test_location_on_land.py`) requires the permit polygon and collars plus
  a 25 km buffer to lie on a Natural Earth land polygon for every committed configuration. Maps, the
  GIS layers and the committed A3 figures were regenerated. The location remains fictional.
- Certified reference material values were written with two decimals, so the Cu SD of CRM-L (0.006)
  and CRM-M (0.014) became 0.01 and the QA/QC control limits were wrong. `crm.csv` now keeps the exact
  values, with a write-read round-trip test; the QA/QC findings were unchanged by the fix.
- `pgm standards check` now reports duplicate primary keys (`STD-PK`), as PostGIS would; the
  key list is tied to the PostGIS DDL by a test.
- Wording that overclaimed was corrected: the deposit is simplified but internally consistent;
  exchange files are intended for import into mining packages and were never tested in them (the
  round-trip table is a self round trip); nothing asserts how Surpac stores its own files (phase 2
  then stopped writing a DTM); the QField template is not field-tested; the magnetic data are
  synthetic, not a computed reduction to the pole (phase 2 replaced them with a forward-modelled
  dipole field and analytic-signal evidence).
- The prospectivity ROC AUC is labelled a consistency check, not a blind test, and is now also
  reported without the drilling-derived contact layer.
- The illustrative resource is shown rounded and labelled; phase 2 replaced the unconstrained table
  with a statement inside an illustrative pit shell.
- The project GeoPackage and PostGIS now publish the curated drillhole database (repaired and
  de-duplicated) instead of the raw one minus the holes that failed integrity. The raw records
  kept duplicate sample ids and similar defects that SQLite stored silently and PostGIS rejected, so
  the live PostGIS job failed. `pgm gis` and `pgm crs` need the output of `pgm curate` and say so
  when it is missing; the curated `assay.csv` now carries the value flags.

### Added

- A constraint-parity test that checks the published layers against the PostGIS DDL (primary keys,
  foreign keys, checks, overlaps, SRID) without a database.

## [0.1.0] - 2026-12-10

First public release.

### Added

- Synthetic porphyry Cu-Au data generator with a known true grade field and injected data
  defects (`pgm synth`).
- Drillhole validation, QA/QC (CRM bias, blank contamination, duplicate precision) and rule-based
  curation with a full audit log (`pgm validate`, `pgm qaqc`, `pgm curate`).
- Minimum-curvature desurvey, length-weighted compositing, capping and below-detection policy
  (`pgm composite`).
- 3D implicit geological model with GemPy and a 10 m block model (`pgm model`, `pgm blockmodel`).
- Domain-based estimation: declustering, variograms, ordinary kriging, nearest-neighbour and IDW
  references, swath plots, validation against the true field, classification and an illustrative
  resource report (`pgm estimate`). Global mean gate against the nearest-neighbour declustered mean
  (ADR-0007).
- Interoperability exports and round trips: drillhole CSV sets, OMF, DXF, GOCAD TSurf, Surpac
  strings, block model CSV (`pgm interop`).
- GIS delivery: project GeoPackage with data standards as code, QML styles, CRS chain with a legacy
  datum demonstration, permit boundary, A3 maps and a PostGIS schema (`pgm gis`, `pgm standards`,
  `pgm permit`, `pgm maps`).
- Exploration targeting with fuzzy overlay and ranked drill targets (`pgm targets`).
- Field data template and import with validation for QGIS and QField (`pgm field`).
- Static site with landing page, MapLibre web map, three.js 3D viewer and technical report
  (`pgm site`), published through GitHub Pages.
- Two training notebooks with exercises and solutions, and a workshop agenda.
- GitHub Actions: lint, format, strict types, import contracts, tests with coverage gate, pipeline
  on the small configuration, notebooks, live PostGIS job, and Pages deployment.

### Known limitations

See `docs/limitations.md`.
