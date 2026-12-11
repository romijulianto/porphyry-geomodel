# porphyry-geomodel

**From raw drillhole data to a 3D geological model, a kriged resource estimate, GIS layers, a web map and a 3D viewer, in one reproducible, tested Python workflow.**

[![CI](https://github.com/romijulianto/porphyry-geomodel/actions/workflows/ci.yml/badge.svg)](https://github.com/romijulianto/porphyry-geomodel/actions/workflows/ci.yml)
[![Pages](https://github.com/romijulianto/porphyry-geomodel/actions/workflows/pages.yml/badge.svg)](https://romijulianto.github.io/porphyry-geomodel/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](pyproject.toml)

> **Synthetic data, fictional location.** Every number, map and model here comes from a seeded
> generator for a made-up porphyry copper-gold prospect ("Bukit Hijau"). Nothing is real, nothing
> is a mineral resource statement. The prospect is placed in the interior of Borneo (Central
> Kalimantan) only because the site is in UTM zone 50S and on land, so that the maps and the
> coordinate chain work. Geologically it is implausible for a porphyry: the point lies in the
> Barito Basin, a sedimentary basin. The name and the location are fictional, and any
> overlap with real tenements, forest areas or communities is coincidental
> ([`docs/indonesian-data-sources.md`](docs/indonesian-data-sources.md)).

![3D geological model: topography, porphyry stock, dyke and drillholes coloured by copper grade in doubling log classes, mine-grid axes, scale bar and north arrow](docs/figures/geology_model.png)

**Live:** [site](https://romijulianto.github.io/porphyry-geomodel/) ·
[interactive web map](https://romijulianto.github.io/porphyry-geomodel/map.html) ·
[3D viewer](https://romijulianto.github.io/porphyry-geomodel/viewer.html) ·
[technical report](https://romijulianto.github.io/porphyry-geomodel/report.html)

## 60-second summary

**Problem.** Exploration decisions rest on drillhole databases that arrive with errors: overlapping
intervals, text in numeric columns, a biased reference-material batch, contaminated blanks, a collar
with a wrong elevation. Geologists, GIS engineers and mine planners then have to move the same data
through several packages (database, 3D modelling, geostatistics, GIS, mine planning) without losing
integrity, units or coordinates.

**What the workflow does.** It generates a simplified but internally consistent synthetic deposit **with a known truth**, then
treats it like a real project: receive collars as SRGI2013 GNSS fixes and downhole surveys in
their instrument's north, validate and QA/QC the database, curate it with an audit log, load it
into PostGIS, desurvey and composite, build an implicit 3D geological model with a fault
interpreted from the data, estimate grades by ordinary kriging, validate the estimate against the
truth, classify and report an illustrative resource, exchange the model with other mining software
through open and documented formats, publish standards-checked GIS layers and a QGIS project, rank
drill targets, and deliver a web map, a 3D viewer and a technical report.
Because the truth is known, every step has a measurable result instead of an opinion.

**Results** (default configuration: 120 holes, 28,905 assay samples plus 5,065 QC inserts; the hosted site, its report and every figure here come from the same run of `configs/default.yaml`, see [`docs/publish.md`](docs/publish.md); the two training notebooks run the small configuration and say so):

| Step | Result |
|---|---|
| Validation and curation | 46 issues found by the validator (27 errors, 0 left after curation); every treatment is logged as one of 103 queries with an owner (17 closed, 86 open), 44 of them magnetic survey azimuths interpolated where the field was disturbed; no hole excluded, and a frozen, versioned extract feeds the modelling |
| Database and blind test | PostGIS schema with 15 code tables, the assay store as sample / dispatch / result tables with a best-value view, CHECK constraints, 5 exclusion constraints against overlapping intervals, collars as `PointZ` on SRGI2013, a read-only and an editor role and an audit trigger; spatial SQL for permit overlap in hectares on the geography type, collars outside the permit, composites near the modelled stock, pit-shell overlap with each constraint layer and QC failures by batch; every GeoPackage layer loaded or skipped by name, tested live in CI. A blind defect set with its own seed and catalogue (87 defects of 23 types, some with no rule written for them): 61 found (70 %), 0 false positives |
| QA/QC | The failed reference-material batch is quantified (+10.6 % Cu), 4 contaminated blanks and 2 mislabelled standards flagged, 52 re-assays requested and returned: sample / dispatch / result with a best-value rule; umpire checks (about 5 % of the pulps at a second laboratory: Cu +1.6 % [+1.4, +1.8], Au -2.1 % [-2.4, -1.8], RMA slopes 1.015 and 0.975, HARD p90 3.1 % and 4.3 %, inside the assumed limits); duplicate precision checked per type (field, coarse reject, pulp) |
| Geological model | Ground surface from the project DTM, 0.60 m RMSE from the true ground (24.1 m on the phase-3 run, when it was interpolated from the collars; the collars now check the DTM: 0.78 m RMS); 97.3 % agreement with the logs and 98.3 % with the true geology at 15,451 composites, with a fault interpreted from the data (dip 70.5 degrees, throw 34 m), not taken from the generator; 98.0 % lithology and 99.0 % weathering accuracy at 6,000 random points; stock F1 0.85 against the true stock (gate 0.80) |
| Estimation | Ordinary kriging on a 20 x 20 x 10 m parent chosen by neighbourhood analysis beats nearest neighbour in every domain: Cu RMSE 0.045 against 0.067 % at block support (32 % lower; inverse distance 0.046), correlation with the true grade 0.85; in the stock 0.158 against 0.236 (r 0.52); leave-one-hole-out cross-validation per domain; no block estimated more than 45 m below the drilling |
| Mean check | Kriged mean within 4.4 % of the nearest-neighbour declustered mean in all four gated domains (stock, proximal and distal halo, supergene blanket); the 5 % gate passes everywhere (ADR-0007) |
| Illustrative resource statement | 31 Mt at 0.22 % Cu and 0.23 g/t Au (68 kt Cu, 230 koz Au) inside an illustrative pit shell above an NSR cut-off of US$9/t, constrained by permit, protection forest, river buffer and neighbouring IUP (ADR-0027): 28 Mt Indicated at 0.21 % Cu and 2.8 Mt Inferred at 0.36 % Cu, with tonnage from the measured core densities. The river buffer (an illustrative 90 m band) is the constraint that binds: without the constraints the shell would report 59 Mt at 0.25 % Cu; both shell outlines are on the A3 permit sheet, in the GeoPackage and measured in PostGIS; rounded to two significant figures and two decimals. **Synthetic data, illustrative only: not JORC 2012 or KCMI 2017 compliant, no Competent Person** |
| Classification | Indicated needs two holes, the nearest composite inside the first-structure Cu variogram ellipsoid, a kriging efficiency of at least 0.30 and a slope of at least 0.60; Inferred a composite within 90 m; thresholds from the variograms and the neighbourhood analysis, not the truth (ADR-0030). Bias against the truth: stock Indicated +2 %, Inferred +7 % (the stock between the holes, efficiency 0.13, which is why Inferred grades above Indicated: it is the less certain grade, not the better one); a stock block more than 45 m from any stock intercept carries no class (ADR-0026) |
| Targeting | Fuzzy prospectivity against the true footprint: ROC AUC 0.983 (95 % seeded bootstrap interval 0.977 to 0.988 by cells, 0.969 to 0.996 by 100 m blocks) on only 18 positive cells (1.1 ha), 0.982 without the drilling-derived contact layer, 0.986 on average over four blocked spatial cross-validation folds that hold 2 to 10 positive cells each. The magnetic layer is the analytic signal of a field forward-modelled with the WMM inclination and total field. The geochemical layer grids the soil survey alone; rock chips are posted as points. A consistency check, not a blind test: the surface data and the truth come from the same synthetic geometry |
| Interoperability | 6 export formats plus 4 package header profiles of the drillhole CSV, with self round-trip checks of the repository's own writers and readers (CSV, OMF, DXF, GOCAD TSurf, Surpac `.str` strings with the repository's own `.tri` table, block CSV with a JSON sidecar); dip sign and field names checked against vendor help for Leapfrog, Datamine and Micromine, Surpac unverified; no Surpac DTM is written; not tested in any mining package; `pgm minegrid` also writes the permit, overlays, river buffer, neighbouring permit and drill targets, and the DTM (TIN and ASCII grid), in the mine grid, with the grid published as WKT2, a PROJ pipeline and JSON in `gis/mine_grid/` ([`docs/interoperability.md`](docs/interoperability.md)) |
| QGIS deliverables | `gis/qgis/` holds a QGIS 4.2.3 project (relative GeoPackage sources, A3 permit layout and one atlas page per drill target at standard scales, UTM grid with a DMS graticule, DejaVu Sans, rendered PNG and PDF) and a Processing model for permit overlap in hectares that matches the pipeline table within 0.0005 ha; built headless with a local QGIS, not a dependency of this package; a project saved by QGIS 4 may not open in QGIS 3.x (TD-025) |
| GIS and geodesy | Project GeoPackage and field layers, 43 layers checked, 0 data-standard violations; deliverables in SRGI2013 / UTM 50S (EPSG:9490) with heights above EGM2008; collars delivered on SRGI2013 with ellipsoidal heights and downhole readings in their instrument's north, converted on load; mine grid fitted to control points (scale 1.0001765 +/- 4.1 ppm); CRS round trip below 0.0001 mm (a consistency check, not an accuracy check); a hand-coded transverse Mercator agrees with PROJ to below 1 micrometre |

The one honest weakness is stated up front: the implicit model over-extends the porphyry stock
(precision 0.75), which biases the estimate in that domain about 20 % high (kriged 0.315 % Cu against a true 0.262 %). See
[`docs/limitations.md`](docs/limitations.md).

## Skills demonstrated

Generic requirements of a senior GIS engineer in mineral exploration, and where each one is shown.

| Requirement | Where it is shown |
|---|---|
| Geoscience database design, PostGIS and SQL | [`sql/postgis/schema.sql`](sql/postgis/schema.sql) (code tables, CHECK and foreign-key constraints, exclusion constraints against overlapping intervals), [`roles.sql`](sql/postgis/roles.sql) and [`audit.sql`](sql/postgis/audit.sql) (read-only and editor roles, audit trigger), [`views.sql`](sql/postgis/views.sql) and [`functions.sql`](sql/postgis/functions.sql) (overlap on geography, 3D distance to the stock TIN), `infrastructure/postgis.py`, live PostGIS job in [CI](.github/workflows/ci.yml); [`docs/data-dictionary.md`](docs/data-dictionary.md) |
| QA/QC and data integrity | Validation rules and curation log (`application/validation/`, `domain/validation.py`, `domain/curation.py`), CRM, blank and duplicate review (`domain/qaqc.py`), training notebook 1, a blind defect set scored as measured ([`docs/data-quality.md`](docs/data-quality.md)) |
| CRS, datums, transformations | `domain/crs.py`, `domain/helmert.py`, `domain/azimuth.py`, `domain/transverse_mercator.py`, `domain/plate_motion.py`, `infrastructure/crs_chain.py`: SRGI2013 / UTM 50S (EPSG:9490) as the project CRS, plate motion since the 2012.0 datum epoch from a cited model, orthometric heights above EGM2008 with an explicit vertical datum on every 3D layer, a mine grid fitted to control points, the azimuth chain from instrument to mine grid, legacy datums with the chosen operation and its accuracy recorded, geodesic against planar areas ([`docs/geodesy.md`](docs/geodesy.md), [`docs/data-standards.md`](docs/data-standards.md)) |
| Spatial analysis and exploration targeting | Fuzzy-logic overlay and ROC validation (`domain/fuzzy.py`, `domain/targeting.py`, [`docs/targeting.md`](docs/targeting.md)), geochemistry and magnetics gridding |
| 3D modelling interoperability | Open exchange formats documented for import into Leapfrog, Micromine, Datamine and Surpac (not tested in licensed software): OMF, DXF, GOCAD TSurf, Surpac-style string files, drillhole and block CSV with self round-trip tests and a UC-5 import-back ([`docs/interoperability.md`](docs/interoperability.md)) |
| Resource modelling support | Domaining, declustering, variography (axes ordered by range, models exported in Datamine variogram fields with the rotation convention stated), ordinary kriging, swath plots, validation against the truth, classification by variogram range and kriging efficiency, and grade-tonnage ([`docs/methodology.md`](docs/methodology.md)) |
| Maps and regulatory layouts | A3 permit map (1:10,000) with vertex table and geodesic area, synthetic overlays with an overlap table, drill plan, prospectivity map, each a vector PDF with a title block, UTM grid, DMS graticule and north diagram ([`docs/figures/`](docs/figures/), `infrastructure/maps/`, ADR-0032); orthographic 3D figures with a true scale bar (`*_ortho.png`); a QGIS project with styled layers, an A3 layout, an atlas per drill target and a Processing model for the permit overlap, built headless with PyQGIS ([`gis/qgis/`](gis/qgis/README.md)); where the real Indonesian layers come from ([`docs/indonesian-data-sources.md`](docs/indonesian-data-sources.md)) |
| Data standards | Naming, code lists, CRS and metadata rules as code, checked by `pgm standards check` ([`docs/data-standards.md`](docs/data-standards.md)) |
| QField template and validating import (not field-tested) | Mapping template, constraints, generated sample dataset and validating import ([`docs/field-data.md`](docs/field-data.md)) |
| Python automation | One `pgm` CLI for 20+ steps, typed config, deterministic seeds, 85 %+ coverage gate on domain and application |
| WebGIS | MapLibre web map and three.js 3D viewer built by `pgm site` ([`site/`](https://romijulianto.github.io/porphyry-geomodel/)) |
| Training | Two notebooks with exercises and solutions and a workshop agenda ([`docs/training.md`](docs/training.md)) |
| Engineering practice | Clean architecture enforced by import-linter, specs, ADRs and tests for every step, CI/CD, [`docs/tech-debt.md`](docs/tech-debt.md) |

## Commercial mining software: equivalence and licences

No commercial mining software was used to build this repository, and no proficiency in any of it is
claimed. Product names (Surpac, Datamine, Leapfrog, Micromine, Vulcan, Isatis.neo, Supervisor) belong
to their owners; the project is not affiliated with or endorsed by any vendor and writes only open,
documented exchange formats (CSV, DXF, OMF, GOCAD TSurf, Surpac text files), none of them validated in
licensed software. Each step maps to a commercial counterpart: GemPy for implicit modelling, gstools
and an in-house kriging engine for variography and estimation, ezdxf and `omf` for exchange, PostGIS
and GeoPackage for the drillhole database. The author intends to learn the commercial packages through
official channels. Step-by-step mapping, delivery notes and comparison:
[`docs/commercial-software-equivalence.md`](docs/commercial-software-equivalence.md).

## For geologists

- **Method in one paragraph.** Assays are desurveyed by minimum curvature and composited to 4 m
  with length weighting (below-detection values at half the limit, slivers under 2 m excluded); a
  top-cut is applied per domain only where the log-probability plot shows an outlier population. A
  GemPy implicit model of the porphyry stock, host contact and dyke (both offset by an
  interpreted fault) and weathering surfaces, under the project DTM as the ground surface, is validated against the logs, a hold-out set and the truth. Estimation domains combine
  lithology and weathering; standardised variograms are oriented by direction fans, with a
  downhole nugget and written acceptance criteria; the stock/halo contact is profiled to choose a
  hard or soft boundary. Grades are estimated by local ordinary kriging on a parent cell chosen by
  neighbourhood analysis, with 10 m sub-blocks, nearest-neighbour and inverse-distance checks and
  leave-one-hole-out cross-validation. Classes are smoothed into volumes; the statement is
  reported inside a maximum-flow pit shell constrained by the permit and the land status (ADR-0027)
  above an NSR cut-off.
- **Audit it.** [`docs/methodology.md`](docs/methodology.md) gives every step, parameter, number and
  the reason for each choice; [`docs/adr/`](docs/adr/) records the decisions, including why the
  global mean check compares kriging with the nearest-neighbour declustered mean (ADR-0007).
- **Validation.** Kriging against the true field at block support: Cu bias +0.005 %, correlation
  0.85; swath plots, a visual check section and leave-one-hole-out cross-validation accompany every
  domain.
- **Limitations.** Synthetic data; the late porphyry phase and the breccia are modelled as part of
  the stock; stock over-extension bias; part of the trend left in the halo variogram; one
  variogram orientation per shell; no change-of-support correction; illustrative economics, recoveries and
  classification. Full list: [`docs/limitations.md`](docs/limitations.md).

## For engineers

```mermaid
flowchart TB
  I[interfaces: Typer CLI, settings] --> A
  INF[infrastructure: GemPy, gstools, PyVista, GeoPackage, PostGIS, pyproj, matplotlib] --> A
  A[application: one use case per step, ports as Protocols] --> D
  D[domain: entities and pure functions, stdlib and numpy only]
```

- **Clean architecture.** Dependencies point inward; `import-linter` fails the build if the domain
  imports an engine or the application imports an adapter. Use cases depend on ports
  (`typing.Protocol`), so GemPy, the kriging engine, GeoPackage or PostGIS can be swapped or faked.
  Validation rules are strategy classes (open/closed); one desurvey and one compositing routine are
  shared everywhere (DRY). Details: [`docs/architecture.md`](docs/architecture.md).
- **Run it** (Python 3.12 and [uv](https://docs.astral.sh/uv/)):

  ```bash
  uv sync
  uv run pgm all --config configs/ci-small.yaml    # about 1 minute, 16 holes
  uv run pgm all --config configs/default.yaml     # full deposit, about 15 to 20 minutes
  uv run pgm site                                  # builds site/ (open site/index.html)
  uv run pgm --help                                # one command per step
  ```

  On Linux, headless 3D rendering needs a virtual display (`xvfb-run -a uv run pgm all ...`).
  Outputs go to `outputs/` (git-ignored). Optional PostGIS adapter: `uv sync --extra postgis`
  and `PGM_POSTGIS_URL` (the tests that use it run in CI).
- **Test it.**

  ```bash
  uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
  uv run pytest --cov=porphyry_geomodel.domain --cov=porphyry_geomodel.application --cov-fail-under=85
  ```

- **Extend it.** Add a validation rule by implementing `ValidationRule`; add an export format as an
  adapter behind the interchange port; add a configuration under `configs/`. Read
  [`CONTRIBUTING.md`](CONTRIBUTING.md) and the open items in [`docs/tech-debt.md`](docs/tech-debt.md).

## Data and licenses

| Material | License and source |
|---|---|
| Code | MIT, see [`LICENSE`](LICENSE) |
| Synthetic data (`data/raw/`, generated outputs) | CC BY 4.0, attribution Romi Julianto; fictional |
| Regional porphyry deposits | USGS Open-File Report 2008-1155 (Singer, Berger and Moring, 2008), public domain; credit required |
| Country boundaries | Natural Earth, public domain |

Sources, retrieval dates and checksums: [`data/external/SOURCES.md`](data/external/SOURCES.md).
Dictionary of every table and layer: [`docs/data-dictionary.md`](docs/data-dictionary.md).

**Data quality test.** Besides the defect set of the generator, a second, independent injector (its
own seed and catalogue, 23 defect types, 87 defects, `uv run pgm blind`, written to the git-ignored
`data/blind/`) tests the validator on defects it was not written against. As measured on the
integrated default run of phase 4 (as on the phase-3 data): 61 of 87 found (70 %), 0 false positives; the 15 types with a rule are
found every time, the delivered-schema height mistake added at the phase-3 integration is caught by the
collar-elevation rule, and the 7 other types without a rule never are. The rules were not tuned afterwards. Method, per-type table and caveats:
[`docs/data-quality.md`](docs/data-quality.md).

## Disclaimer

All data are synthetic and the location is fictional. The resource table is illustrative: it is not
reported under JORC 2012 or KCMI 2017, no Competent Person has reviewed it, and it must not be used
for any investment, permitting or reporting decision. Third-party product names are used only to
describe file-format compatibility; no file has been tested in those products
([`docs/limitations.md`](docs/limitations.md)).

## How this was built

This repository was developed with AI coding assistants working under my direction. I set the
scope, the requirements and the acceptance criteria (`specs/`), chose the tools and methods, reviewed
the results and decided what to keep or change (`docs/adr/`). The assistants wrote most of the code,
tests and documentation. The remediation phases (specs 003 and 004) were driven by blind reviews from
a separate AI reviewer prompted to act as a senior resource geologist, not by a human reviewer.

What I answer for is the judgement: the choice of open-source tools as stand-ins for commercial
mining software, the geodesy and data-management decisions, and the honesty of the claims. Commit
messages name only the author by convention (`.githooks/commit-msg`); this section, not the commit
log, is where the assistance is disclosed.

## Author

Romi Julianto, GIS and WebGIS engineer.
[GitHub](https://github.com/romijulianto) ·
[LinkedIn](https://www.linkedin.com/in/romijulianto)

Cite this work with [`CITATION.cff`](CITATION.cff). Changes: [`CHANGELOG.md`](CHANGELOG.md).
