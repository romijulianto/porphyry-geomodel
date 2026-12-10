# Changelog

All notable changes are listed here. The project follows Semantic Versioning and the format of
Keep a Changelog. All data are synthetic and the location is fictional.

## [Unreleased]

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
  values, with a write-read round-trip test; the QA/QC findings (biased batch B0663, four
  contaminated blanks) are unchanged.
- `pgm standards check` now reports duplicate primary keys (`STD-PK`), as PostGIS would; the
  key list is tied to the PostGIS DDL by a test.
- Wording that overclaimed was corrected: samples are diamond-core only; the deposit is simplified
  but internally consistent; exchange files are intended for import into mining packages and were
  never tested in them (the round-trip table is a self round trip); the Surpac `.dtm` description no
  longer asserts how Surpac stores its files; the QField template is not field-tested; the magnetic
  data are a synthetic residual field (RTP-equivalent), not a computed reduction to the pole.
- The prospectivity ROC AUC is labelled a consistency check, not a blind test, and is now also
  reported without the drilling-derived contact layer.
- The illustrative resource is shown rounded (three significant figures, grades to two decimals) and
  states that no pit shell or other RPEEE test constrains it.
- The project GeoPackage and PostGIS now publish the curated drillhole database (118 holes, repaired
  and de-duplicated) instead of the raw one minus the holes that failed integrity. The raw records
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
