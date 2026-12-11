# Solution architecture

## 1. Workflow

```mermaid
flowchart LR
  subgraph Sources
    S1[Synthetic generator<br/>seeded porphyry Cu-Au]
    S2[Public data<br/>USGS, Natural Earth]
  end
  subgraph Data foundation
    D1[(Drillhole DB<br/>GeoPackage / PostGIS)]
    V[Validation rules<br/>integrity report]
    Q[QA/QC<br/>CRM, blanks, duplicates]
  end
  subgraph Geology
    DS[Desurvey<br/>minimum curvature]
    C[Composite + cap<br/>BDL policy]
    G[GemPy implicit model<br/>lithology + weathering]
  end
  subgraph Estimation
    VA[Variography<br/>gstools]
    OK[Local ordinary kriging<br/>+ NN / IDW checks]
    BM[(Block model)]
    VAL[Validation<br/>swaths, true-field error]
    R[Resource report<br/>illustrative classes]
  end
  subgraph Delivery
    GIS[GeoPackage + QML<br/>CRS chain]
    MAP[Cartographic maps]
    V3D[PyVista PNG + HTML viewer]
    WEB[GitHub Pages]
  end
  S1 --> D1 --> V --> Q --> DS --> C --> G --> BM
  C --> VA --> OK --> BM --> VAL --> R
  S2 --> GIS
  BM --> GIS --> MAP
  BM --> V3D --> WEB
  R --> WEB
```

## 2. Layers (clean architecture, ports and adapters)

```mermaid
flowchart TB
  I[interfaces<br/>Typer CLI, config loading] --> A
  INF[infrastructure<br/>GemPy, gstools, PyVista, GeoPackage, PostGIS,<br/>matplotlib, pyproj, downloaders, synthetic generator] --> A
  A[application<br/>use cases + ports Protocols] --> D
  D[domain<br/>entities, value objects, rules, pure math]
```

- **domain** (`src/porphyry_geomodel/domain`): `Collar`, `SurveyStation`, `Interval`,
  `Drillhole` (aggregate that guards interval integrity), `Assay`, `QcSample`, `Crm`,
  `Composite`, `BlockModelDefinition`, `Domain`, `ValidationIssue` and `Severity`; pure
  functions: minimum-curvature desurvey, length-weighted compositing, capping, BDL policy,
  CRS-free geometry. Depends on the standard library and numpy only.
- **application** (`.../application`): one class per use case with a single `execute` method:
  `ValidateDatabase`, `ReviewQaqc`, `DesurveyHoles`, `CompositeAssays`, `BuildGeologicalModel`,
  `FitVariograms`, `EstimateGrades`, `ValidateEstimate`, `ClassifyResources`, `ReportResources`,
  `ExportGis`, `RenderViews`. Ports are `typing.Protocol`s: `DrillholeRepository`,
  `StructuralModeller`, `VariogramFitter`, `GradeEstimator`, `BlockModelStore`, `Renderer`,
  `MapPublisher`, `ExternalDataSource`. Validation rules are small strategy classes behind a
  `ValidationRule` protocol, so a rule is added without touching the validator (open/closed).
  Phase 4 adds the pit-shell constraints and layers (`pit_constraints.py`, `BuildPitShellLayers`,
  ADR-0027), the DTM as the model ground (ADR-0028), the mine-grid export (`ExportConstraints`,
  `ExportDtm`, ADR-0029, sharing the ring transform and the DTM grid with the pit shell, ADR-0033),
  classification evidence per block (ADR-0030), the assay store with umpire review (ADR-0031) and
  the cartographic sheet conventions (ADR-0032).
- **infrastructure**: adapters implementing the ports: `CsvDrillholeRepository`,
  `GeoPackageRepository`, `PostgisRepository` (optional extra), `GempyModeller`,
  `GstoolsVariogramFitter`, `LocalOrdinaryKriging` (scipy KD-tree neighbourhood, vectorised
  solves, gstools covariance), `NearestNeighbourEstimator`, `InverseDistanceEstimator`,
  `PyvistaRenderer`, `MatplotlibCharts`, `GeoPackagePublisher`, `PyprojCrsChain`,
  `UsgsDownloader`, `SyntheticPorphyryGenerator`, and the static-site builder (`infrastructure/site/`,
  Jinja2 templates in `site/templates/`, a small Markdown converter, glTF export for the 3D viewer).
- **interfaces**: `pgm` Typer CLI (`synth`, `validate`, `qaqc`, `curate`, `composite`, `model`,
  `blockmodel`, `estimate`, `report`, `interop`, `crs`, `geochem`, `gis`, `target`, `external`,
  `maps`, `minegrid`, `field`, `standards`, `viz`, `site`, `blind`, `notebooks`, `all`) and a composition root that wires adapters into use cases from a pydantic
  settings object loaded from `configs/*.yaml`.

Principles: single responsibility per use case and adapter; dependency inversion through ports;
DRY through shared domain functions (one desurvey, one compositing routine used everywhere);
pure domain code is unit-tested without I/O; adapters get thin integration tests; one
end-to-end test runs the whole pipeline on a small config. Trade-off: ports add indirection
that a notebook would not need; they pay off because each engine (GemPy, the kriging engine,
GeoPackage or PostGIS) can be swapped or faked in tests, which is the point being demonstrated.

## 3. Drillhole data model

```mermaid
erDiagram
  COLLAR ||--o{ SURVEY : has
  COLLAR ||--o{ ASSAY : has
  COLLAR ||--o{ LITHOLOGY : has
  ASSAY ||--o| QC_SAMPLE : "may be"
  CRM ||--o{ QC_SAMPLE : certifies
  COLLAR { string hole_id PK; float easting; float northing; float ellipsoidal_height_m; string survey_method; float max_depth; string hole_type; date drilled_on }
  SURVEY { string hole_id FK; float depth; float azimuth; string north_ref; string instrument; float dip }
  ASSAY { string sample_id PK; string hole_id FK; float from_m; float to_m; float cu_pct; float au_ppm; string batch_id }
  LITHOLOGY { string hole_id FK; float from_m; float to_m; string lith_code; string weathering }
  QC_SAMPLE { string sample_id PK; string qc_type; string crm_id; string parent_sample_id }
  CRM { string crm_id PK; float cu_cert; float cu_sd; float au_cert; float au_sd }
```

The delivered collar carries the surveyor's SRGI2013 / UTM 50S fix and ellipsoidal height, and the
survey its azimuth in the instrument's own north (`north_ref`). The mine-grid collar (`x_mine`,
`y_mine`, `z_rl`) and mine-grid azimuths are derived on load (ADR-0020, ADR-0021); the domain
`Collar` works on the mine grid.

The project database (GeoPackage and PostGIS) is built from the **curated** tables written by
`pgm curate`, never from the raw ones: the raw data carry injected defects (duplicate sample ids,
overlaps) that SQLite would store silently and PostGIS rejects. In PostGIS the integrity rules become
constraints: `CHECK (from_m < to_m)`, foreign keys, and an
exclusion constraint on `(hole_id, numrange(from_m, to_m))` that forbids overlapping intervals.

## 4. Coordinate reference systems

Local mine grid (rotated, false origin, RL = elevation + 1000 m) ↔ SRGI2013 / UTM zone 50S
(EPSG:9490) through a 2D similarity transform fitted by least squares to control points, plus a
vertical offset (elevations are orthometric above EGM2008), then ↔ geographic SRGI2013 and
WGS 84 (EPSG:4326) through pyproj. Round-trip error is tested below 1 mm. The location is
fictional; see `geodesy.md`.

## 5. Repository layout

```
porphyry-geomodel/
├─ src/porphyry_geomodel/{domain,application,infrastructure,interfaces}/
├─ tests/{unit,integration,e2e}/
├─ configs/{default.yaml,ci-small.yaml}
├─ data/{external,raw,processed}/        # raw = synthetic output; processed git-ignored
├─ docs/{architecture.md,methodology.md,data-dictionary.md,limitations.md,tech-debt.md,adr/,figures/}
├─ gis/{styles/*.qml, qgis/porphyry_geomodel.qgz (optional, built with QGIS 4 if present)}
├─ notebooks/walkthrough.ipynb           # narrative tour that calls the use cases
├─ docker/compose.postgis.yml
├─ .github/workflows/{ci.yml,pages.yml}
├─ .githooks/commit-msg  ·  pyproject.toml  ·  uv.lock  ·  CITATION.cff  ·  LICENSE
```

## 6. Delivery

GitHub Actions `ci.yml`: uv sync, ruff, mypy, import-linter, pytest with coverage, end-to-end run
on `configs/ci-small.yaml`. `pages.yml`: full run of `configs/default.yaml`, the run the README
and the methodology quote, then publish `site/` (3D viewer, report, figures) to GitHub Pages; every
page names the configuration it was built from.
