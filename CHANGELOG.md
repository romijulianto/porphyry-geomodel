# Changelog

All notable changes are listed here. The project follows Semantic Versioning and the format of
Keep a Changelog. All data are synthetic and the location is fictional.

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
