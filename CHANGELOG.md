# Changelog

All notable changes are listed here. The project follows Semantic Versioning and the format of
Keep a Changelog. All data are synthetic and the location is fictional.

## [Unreleased]

### Phase 3: GIS deliverables (spec 004, AC77-AC81, ADR-0025)

- **QGIS project (AC77, AC78).** `gis/qgis/` holds a QGIS 4.2.3 project built headless with PyQGIS (relative GeoPackage sources, A3 permit layout, atlas per drill target, rendered PNG and PDF), a Processing model `permit_overlap_ha.model3` run with `qgis_process` and compared with the pipeline overlap table (largest difference 0.0005 ha), and the ArcGIS Pro equivalents. A stdlib test checks the `.qgz`. No repository dependency was added.
- **Interop (AC79).** Datamine and Micromine dip signs confirmed against vendor help and followed; the Datamine profile now writes positive-down dip; Surpac stays unverified. Export count is 6 formats plus 4 drillhole header profiles, derived from code.
- **3D figures (AC80).** Scale bar, north arrow, mine-grid axes and Cu doubling log classes.
- **Targeting (AC81).** Soil gridded alone, rock chips posted; AUC 0.977 with a seeded bootstrap interval (0.960 to 0.994 by block) and 18 positive cells.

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
