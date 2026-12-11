# Commercial mining software: equivalence and licences

Audience: a geologist, resource modeller or hiring manager who asks "can this person work in the
packages we use?". The honest answer is in Section 1: no production use of these packages is
claimed. What the repository shows is the workflow underneath them, done with open tools, and the
data preparation those packages depend on. Sections 2 to 6 map each step to the commercial
counterpart, describe how the outputs would feed a site that runs one of them, compare the two
approaches and give the learning plan.

Everything is **synthetic and fictional** (the Bukit Hijau prospect). Nothing here is a mineral
resource statement; see [`limitations.md`](limitations.md).

## 1. Purpose and licence statement

- **Trademarks.** GEOVIA and Surpac, Datamine and its Studio products, Supervisor and Isatis.neo,
  Seequent and Leapfrog, Micromine, Maptek and Vulcan, and any other product name in this file belong
  to their owners. This project is **not affiliated with, endorsed by or sponsored by** any vendor.
  Names are used only to describe file-format compatibility and which tool performs a comparable
  function.
- **No commercial software was used.** The author did not run, install, crack, share or reverse
  engineer any of these packages. No licence key, cloud-trial abuse or proprietary binary file was
  involved, and no vendor code or documentation text is reproduced.
- **Only open, documented exchange formats are written:** CSV drillhole tables, DXF, Open Mining
  Format (OMF), GOCAD TSurf (ASCII), Surpac-style string **text** files (`.str`) with the
  repository's own triangle table (`.tri`), and block-model CSV
  ([`interoperability.md`](interoperability.md)). **No Surpac `.dtm` file is written**: its layout
  could not be confirmed from an official source. The `.str` files follow a publicly described
  layout and are **not validated in Surpac**; no claim is made about how Surpac stores its own
  files.
- **Not validated in licensed software.** No exported file has been opened in Surpac, Datamine,
  Leapfrog or Micromine. Round trips are checked with open tools only (TD-008 in
  [`tech-debt.md`](tech-debt.md)). Treat every statement below about importing into a package as an
  outline from public documentation, not as a tested procedure.
- **The author's position.** No production use of these packages is claimed, and no proficiency in
  them. The repository demonstrates the concepts they implement (database integrity, desurvey,
  compositing, implicit modelling, variography, kriging, validation, reporting, exchange formats)
  and the GIS and data-preparation work that precedes them. The author intends to learn the
  packages through official channels: vendor training and, where a vendor offers them, academic or
  evaluation licences (to be requested from each vendor; no specific offer, price or programme is
  stated here because none was verified).

**How names are marked in this file.** A name in `code font` or **bold** in a vendor column was
found in the vendor's own documentation on 2026-12-10 (URLs in Section 7). Plain wording is a
generic description of the function, not a menu or process name. Help systems change between
versions, so confirm names in the version a site runs.

## 2. Step-by-step equivalence

Open-source tools are those the repository actually uses (ADR-0001, ADR-0005). "In-house" means the
algorithm is implemented in this repository (tested against hand-solved or independent references)
rather than taken from a library. Abbreviations: DH = drillhole, BM = block model.

### 2.1 Data foundation

| Step | This repo | Open-source tools | Surpac | Datamine Studio RM / OP / EM | Leapfrog Geo / Edge | Micromine Origin & Beyond | Vulcan / Isatis / Supervisor | Exchange format | Gaps against the commercial tool |
|---|---|---|---|---|---|---|---|---|---|
| Drillhole database and import | `pgm synth`; `CsvDrillholeRepository`; GeoPackage and PostGIS via `pgm gis`; `sql/postgis/schema.sql` | PostgreSQL/PostGIS, GeoPackage, SQL constraints (foreign keys, exclusion constraint on intervals) | Geological database tools ("advanced drillhole-data management") | **Drillhole Importer**; static drillholes built with `HOLES3D`; link to a drillhole database | Import of a collar table, a survey table and at least one interval table; ODBC and acQuire sources are listed | Drillhole database compiled from collar, survey, event and interval files (vendor-reported) | Vulcan: Isis database (ASCII mapfile alternative) | Collar, survey, assay and lithology CSV (one folder per package) | No GUI import wizard, no vendor database format, no live link to an acquisition system such as acQuire |
| Validation | `pgm validate`; rule classes in `application/validation/`, `domain/validation.py` (10 defect types, 46 issues found on the default data) | Python rules; PostGIS `CHECK`, foreign keys, exclusion constraint | Import-time checks (generic) | Import-time checks; `VALIDA` compares fields inside a file | Collar max depth, when present, is used to validate interval tables | Validation tools for the drillhole database (vendor-reported) | Not checked | Issues CSV and Markdown report | Commercial importers validate interactively; here every rule is a versioned, tested class and a report |
| QA/QC (CRM, blanks, duplicates) | `pgm qaqc`; `domain/qaqc.py` (CRM control charts and moving-average bias, blank limit 5x detection, HARD per duplicate type, failed-batch quarantine and a re-assay request list) | numpy, matplotlib | Generic: often handled in the database system, outside the modelling package | Generic: as Surpac | Generic: as Surpac | Generic: as Surpac | Generic | CSV plus PNG charts | Per-package QA/QC modules were not verified. Industry practice often runs QA/QC in a dedicated database system, which this repo does not replace |
| Curation with a query register | `pgm curate`; `domain/curation.py`; `queries.csv` (103 queries on the default data, 86 open and 17 closed, 44 of them interpolated magnetic azimuths, each with an owner and its treatment in the extract; no hole excluded) and a frozen, versioned modelling extract with `extract_manifest.json` | Python | Edits in the database tools | Edits in the files | Edits in the project tables | Edits in the database | Not applicable | Curated CSV tables, query register, manifest | The register (who must answer, what the extract did meanwhile) and the frozen extract are the point; commercial tools rarely produce one by default (unverified) |

### 2.2 Geology

| Step | This repo | Open-source tools | Surpac | Datamine Studio RM / OP / EM | Leapfrog Geo / Edge | Micromine Origin & Beyond | Vulcan / Isatis / Supervisor | Exchange format | Gaps against the commercial tool |
|---|---|---|---|---|---|---|---|---|---|
| Desurvey (hole paths) | First stage of `pgm composite`; `domain/desurvey.py`, minimum curvature | numpy (in-house) | Desurvey on database load (generic) | **`DESURV`**, **`HOLES3D`** | Desurvey on import of collar and survey tables; method not verified | Desurvey in the drillhole database (generic) | Not checked | Traces as DXF 3D polylines, OMF line set, Surpac strings | Packages offer several methods; a site must confirm which one it uses so that traces agree within tolerance |
| Compositing and top-cut | `pgm composite`; `domain/compositing.py` (4 m, length-weighted, split at contacts); top-cut per estimation domain in `pgm estimate` (`domain/top_cut.py`), only where the log-probability plot shows an outlier population (the 99.5th-percentile columns of the composite file are display only, TD-016) | numpy (in-house) | Compositing tools (generic; Surpac brochure lists sample compositing) | **`COMPDH`** (composites down each drillhole, can composite over rock types); also bench-based `COMPBE` | **Numeric Composites**, **Category Composites**, **Economic Composites**, **Majority Composites** | Composite tool on drillhole interval data | Supervisor: **top cuts** defined independently or simultaneously, with live statistics | Composite CSV (not exported by the interop step) | Residual and zero/blank handling differ by package and bias variance; the site's convention must be matched |
| Implicit geological modelling (lithology, intrusion, dyke, weathering surfaces) | `pgm model`; GemPy behind a `StructuralModeller` port; 97.3 % agreement with the logs, 98.3 % with the true geology, ground surface from the project DTM | GemPy | **Sectional Geology Modeler**: sectional interpretation of geological, structural and domain models (explicit wireframing) | **Solid and Surface Modelling** (wireframes, manual or automated) | **Geological Models** with surface types **Deposit**, **Erosion**, **Intrusion**, **Vein** and **Stratigraphic Sequence**; **Fault System**; **Numeric Models** (FastRBF interpolation) | Wireframing and implicit modelling (both listed by the vendor), fault integration | Vulcan: implicit modelling in recent releases (vendor-reported) | Surfaces as GOCAD TSurf, DXF, OMF, Surpac text | Weaker: no interactive editing, no contact-point UI, no structural-trend or anisotropy tuning in a GUI, no vein or fault object types (the one fault is handled by unfaulting and refaulting the picks; the late phase and the breccia are modelled as stock). Known result: stock over-extension (precision 0.75) |
| Block model construction and coding | `pgm blockmodel`; `domain/block_model.py`; 10 x 10 x 10 m, axis-aligned, lithology, weathering and domain codes | numpy, shapely | **Block Modeler** ("generate volumetric block models") | **`PROTOM`** builds an empty prototype block model; filling from wireframes follows (process not verified here) | Estimators are evaluated on block models in Edge; block models import as CSV with a text header or with an embedded header | Block model creation (vendor-listed); **Block Model > Assign Blocks** appears in vendor help | Vulcan: **Block Model Utility** and **Construction** submenu, sub-blocks, priorities and surfaces | Block CSV: centroid, size, codes | 10 m sub-blocks inherit the estimate of their parent cell (size from the kriging neighbourhood analysis), so there is no grade at sub-block resolution; no rotation, no percent-inside-wireframe field |

### 2.3 Estimation and reporting

| Step | This repo | Open-source tools | Surpac | Datamine Studio RM / OP / EM | Leapfrog Geo / Edge | Micromine Origin & Beyond | Vulcan / Isatis / Supervisor | Exchange format | Gaps against the commercial tool |
|---|---|---|---|---|---|---|---|---|---|
| EDA and declustering | First stage of `pgm estimate`; `domain/declustering.py`, `domain/statistics.py` (cell declustering over 16 shifted grids) | numpy, scipy, matplotlib | Statistics and geostatistics tools (vendor brochure: "rigorous statistical and geostatistical analyses") | **`STATS`**, **`HISTOG`** | Domained estimation with **Sample Geometry** (data density functions used for declustering) and the **Boundary Validation** chart | Statistics tools (generic) | Supervisor: contacts, top cuts and declustering; Isatis.neo: **Exploratory Data Analysis** | Reports as CSV, Markdown, PNG | Declustering rule is weak on thin shells (ADR-0007). Contact analysis is automated, not interactive, and only the stock contact is profiled |
| Variography | `pgm estimate` (variogram stage); standardised (correlogram) experimental variograms, nugget from the downhole variogram and the duplicates, directional fans, weighted least-squares fit with acceptance criteria, thin sheets unfolded against their base; a domain with too few composites borrows the shape of a fitted model of the same geometry (ADR-0008, ADR-0017) | gstools, scipy | Variogram modelling tools; interface to GSLIB for kriging and conditional simulation (vendor brochure) | **`VGRAM`** (variograms and cross variograms over azimuth and dip), **`VARFIT`**, **`VCONTOUR`** | **Spatial Models** folder with variogram models (Linear, Spherical, Spheroidal; nugget plus up to two structures); axis-aligned, downhole and custom experimental variograms | Variography tools (generic) | Supervisor: variography with 3D viewing and replication across domains; Isatis.neo: variogram models; Vulcan: variogram analysis in its data analyser (vendor-reported) | Variogram JSON and PNG | Fitting is automatic and non-interactive; part of the halo continuity is still a trend (TD-006) |
| Ordinary kriging | `pgm estimate`; `LocalOrdinaryKriging` (own implementation, parent cell, discretisation and sample counts from a kriging neighbourhood analysis, anisotropic search, max 4 per hole), behind a `GradeEstimator` port | numpy, scipy (cKDTree), gstools covariance | Block model estimation (generic) | **`ESTIMA`** ("choice of methods for grade estimation of a block model"); **`ESTIMATE`**; **`COKRIG`** (ordinary and simple kriging, IDW, nearest neighbour) | Edge **Estimators**: Nearest Neighbour, Inverse Distance, Kriging, RBF, evaluated on block models inside a **domained estimation** with hard or soft boundary | Grade estimation (vendor-listed) | Vulcan: **Grade Estimation** and **Univariate Estimation Editor** (IDW or kriging); Isatis.neo: **Kriging** | Estimated block CSV | Own implementation, tested against hand-solved systems but not audited or certified; no change-of-support correction; soft boundaries only between the stock and the halo, and only when the contact profile supports one; no dynamic anisotropy (thin sheets are unfolded instead) |
| NN / IDW validation and swath plots | `NearestNeighbourEstimator`, `InverseDistanceEstimator`; swaths in X, Y, Z (`outputs/estimation/swaths/`); global-bias check against NN declustered mean (ADR-0007) | numpy, matplotlib | Block model validation tools (generic) | **`SWATHPLT`** produces swath-plot data files | Compare estimators on the same block model | Generic | Supervisor: validation with grade trend plots, histograms, QQ plots and grade-tonnage curves | PNG, CSV | The comparison against a known true field exists only because the data are synthetic; real projects rely on reconciliation and hold-out data |
| Classification | `classify_blocks`, called by `EstimateGrades` (ADR-0030: at least two holes, nearest composite inside the first-structure Cu variogram ellipsoid, Cu kriging efficiency at least 0.30 and slope at least 0.60 for Indicated; a composite within 90 m for Inferred; no class for a stock block without a stock intercept within 45 m, ADR-0026), smoothed into contiguous volumes, capped at Inferred near the holes without a survey | numpy | Classification from estimation variables or wireframes (generic) | Classification fields on the block model (generic) | Calculations and filters on block model columns | Generic | Generic | Class column in block CSV | Illustrative only. No geological-continuity assessment, no Competent Person; not JORC 2012 or KCMI 2017 |
| Resource reporting and grade-tonnage | `pgm report`; `report_resources.py`; statement inside an illustrative RPEEE pit shell constrained by the permit and the land-status layers (ADR-0027) above an NSR cut-off per metallurgical domain, an unconstrained sensitivity by Cu cut-off, grade-tonnage curves, comparison with USGS OFR 2008-1155 | numpy, matplotlib | Block model reporting (generic) | **`TONGRAD`** (volume, tonnage and grade for up to 20 grade fields); `TABRES` for reserve tabulation | Reporting from block models (not covered by the page checked) | Resource reporting (vendor-listed) | Vulcan: **Advanced Reserves Editor** (Block > Advanced Reserves); Supervisor: grade-tonnage curves | CSV, Markdown | Not a signed, code-compliant statement; illustrative economics; measured density per estimation domain where at least 30 measurements exist, assumed elsewhere |

### 2.4 Delivery and integration

| Step | This repo | Open-source tools | Surpac | Datamine Studio RM / OP / EM | Leapfrog Geo / Edge | Micromine Origin & Beyond | Vulcan / Isatis / Supervisor | Exchange format | Gaps against the commercial tool |
|---|---|---|---|---|---|---|---|---|---|
| Wireframes and surfaces exchange | `pgm interop`: DH CSV sets, OMF, DXF, GOCAD TSurf, Surpac-style `.str` strings with the repository's own `.tri` triangle table (no `.dtm`), block CSV with a JSON sidecar; independent DXF and OMF checks; read-back to GeoJSON footprints and contours | ezdxf, `omf`, shapely; TSurf and Surpac text written in-house | Surpac `.str` strings and `.dtm` triangulations (third-party pages describe the `.dtm` as binary; not confirmed from the vendor) | **`SUSTPE`** imports a Surpac string file, **`SUPEST`** converts a perimeter file to one, **`SUDTTR`** reads a Surpac v1 `.DTM` | Imports GOCAD `.ts`, Surpac `.dtm`, DXF **Polyface** (release 11/12), Datamine `.asc`/`.dm`, Micromine `.dat`, OBJ; exports GOCAD, DXF, Surpac `.dtm`/`.str`, Datamine, Micromine files; imports Surpac `.str` as polylines | Imports and exports vendor-specific files (Leapfrog lists Micromine `.dat` import and export) | Leapfrog lists Vulcan `.00t` with the Maptek Link extension | TSurf and DXF are the safest common denominators; OMF where supported | Our DXF is R2018 with one 3DFACE per triangle, whereas Leapfrog documents DXF Polyface; no Surpac DTM is written (Surpac would build its own from the DXF or TSurf), and the `.tri` table is a project format. All untested in the packages (TD-008) |
| Plotting, sections and plans | `pgm viz`, `pgm maps`, `pgm site`; PyVista, matplotlib, MapLibre, three.js | PyVista, matplotlib, MapLibre GL JS, QGIS | Graphics and section tools (generic) | 3D design and viewing windows; **Wireframes** and **Digitizing in 3D** topics | Interactive scene | **Vizex** 3D environment | Generic | PNG, PDF, glTF, HTML | No interactive section digitising or on-screen interpretation; static or browser outputs |
| GIS integration and CRS | `pgm crs`, `pgm gis`, `pgm standards check`; `domain/crs.py`; mine grid fitted to SRGI2013 / UTM 50S (EPSG:9490) by a Helmert fit of control points, round trip below 0.0001 mm (a consistency check, not an accuracy check); explicit vertical datum (EGM2008 standing in for InaGeoid2020) | pyproj, GeoPackage, PostGIS, QGIS | Coordinate and projection handling is package-specific (generic) | As Surpac | Imports shapefiles, MapInfo and geodatabase vector data; exports shapefiles | Generic | Generic | GeoPackage, shapefile, GeoJSON | Packages usually work in a project grid and leave datum choice and transformations to the GIS side; that gap is where this repo contributes |
| RPEEE pit shell (TD-001 resolved for RPEEE only); scheduling not implemented | `ReportResources` with a `ClosureSolver` port: the maximum closure of the block values as a minimum cut (`MaxFlowClosureSolver`) on parent cells with 45 degree precedence: an unconstrained shell and a shell constrained by permit, protection forest, river buffer and neighbouring IUP, with the loss to each constraint (ADR-0010, ADR-0027) | scipy (`scipy.sparse.csgraph.maximum_flow`) | **Mine Designer** (bench, berm and ramp design constraints) | **Studio OP** ("complete solution for open pit design and operational scheduling"); the page checked does not mention optimisation | Not applicable | **Beyond**: "mine design, planning and surveying"; optimisation and scheduler modules are vendor-listed in third-party summaries only | Vulcan: 3D mine planning | CSV block values | Two shells (unconstrained and constrained), one overall slope, no nested shells, no design or schedule; commercial optimisers and schedulers are mature and audited |

### 2.5 Desktop GIS: the QGIS project and the ArcGIS Pro equivalent (AC77, AC78)

`gis/qgis/` holds an open desktop-GIS deliverable: a QGIS project (`porphyry_geomodel.qgz`) with
styled layers, an A3 permit layout, an atlas of one page per drill target and a Processing model
(`permit_overlap_ha.model3`) that measures the permit overlap with each overlay in hectares
(`gis/qgis/README.md`). On the default data the model reproduces the pipeline's overlap table to
0.0005 ha for every class (`gis/qgis/overlap_comparison.md`).

The author **has not used ArcGIS Pro** and does not claim to. The table maps each step of the model
to the geoprocessing tool that Esri documents for the same operation, as a reading aid for a team
that works in ArcGIS Pro. Tool names, toolboxes and parameters were read on the vendor pages cited
below on 2026-12-11; none of it was run.

| Model step (QGIS) | ArcGIS Pro geoprocessing tool | Parameters that matter | Notes |
|---|---|---|---|
| `native:intersection`: overlay cut by the permit | **Pairwise Intersect** (Analysis Tools), `arcpy.analysis.PairwiseIntersect(in_features, out_feature_class, {join_attributes}, ...)` | `in_features` = overlay and permit; `join_attributes` to keep the class `code` | Esri describes it as "Computes a pairwise intersection of the input features"; it takes exactly two inputs and does not support ranks, unlike Intersect |
| `native:fieldcalculator`: `$area / 10000` on the ellipsoid | **Calculate Geometry Attributes** (Data Management Tools), `arcpy.management.CalculateGeometryAttributes(in_features, geometry_property, {length_unit}, {area_unit}, {coordinate_system}, ...)` | `geometry_property` = `[["overlap_ha", "AREA_GEODESIC"]]`, `area_unit` = `HECTARES` | `AREA_GEODESIC` is the shape-preserving geodesic area; the planar `AREA` property would repeat the +0.05 % grid-versus-ellipsoid difference the repository reports for the permit |
| `native:aggregate`: sum per class code, and `native:dropgeometries`: plain table | **Summary Statistics** (Analysis Tools), `arcpy.analysis.Statistics(in_table, out_table, statistics_fields, {case_field})` | `statistics_fields` = `[["overlap_ha", "SUM"]]`, `case_field` = `code` | The output is a table, one record per case value, so no separate drop-geometry step is needed |

Sources: Pairwise Intersect <https://doc.esri.com/en/arcgis-pro/latest/tool-reference/analysis/pairwise-intersect.html>;
Calculate Geometry Attributes <https://doc.esri.com/en/arcgis-pro/latest/tool-reference/data-management/calculate-geometry-attributes.html>;
Summary Statistics <https://doc.esri.com/en/arcgis-pro/latest/tool-reference/analysis/summary-statistics.html>
(all read 2026-12-11; the older `pro.arcgis.com` addresses redirect to these).

## 3. How this would be delivered on a site that uses each package

The repository ends where a resource geologist starts. Common rules for all packages:

1. **Agree the grid first.** All outputs are in the local mine grid (RL = elevation + 1000 m). The
   package project should be set up in that grid. The transformation to SRGI2013 / UTM 50S
   (EPSG:9490), the vertical datum and the datum choice are documented by `pgm crs` and belong to the
   GIS engineer; do not let each package re-project silently.
2. **Order of import:** drillhole tables (collar, survey, assay, lithology), then surfaces, then the
   block model, then the estimate.
3. **Check before trusting:** compare hole count, total metres, trace endpoints and a few assay
   intervals with `outputs/curation/curation_report.md` and `outputs/interop/interop_report.md`.
4. **Dip sign.** The repository writes dip negative downward, azimuth clockwise from grid north.
   **Leapfrog Geo documents the opposite default (negative dip points up)**, so with these files the
   option "Negative survey dip points down" must be ticked on import (Leapfrog enables it when most
   dips are negative; `interoperability.md` states the same rule). The default of the other
   packages was not verified: check the dip convention on the first imported hole before importing
   the rest.

**Surpac (GEOVIA).**
- GIS engineer prepares: the curated collar, survey, assay and lithology tables in the `surpac` folder under `outputs/interop/`
  (Surpac orders northing before easting), the drillhole-trace string file and the surface strings.
- Resource geologist does, in Surpac: loads the geological database, desurveys and composites with
  site rules, interprets or imports wireframes, builds the block model, estimates and reports.
- Expected friction: the repository writes no `.dtm` (the format could not be confirmed from an
  official source), and its `.str` files are untested in Surpac. Surfaces should come in through
  DXF or TSurf and be triangulated in Surpac (whether another licensed package upstream can export
  a Surpac DTM directly is not verified here). Surpac's block model is not a CSV; a CSV import and
  conversion step is needed.
- Back to GIS: strings and DTMs as DXF; block model as CSV or text export; the repository's
  read-back reader turns a TSurf or DXF surface into footprint and contour GeoJSON.

**Datamine (Studio RM for resource modelling, Studio EM for exploration to mining, Studio OP for open pit
design and scheduling).**
- Prepared: the Datamine column set (`BHID`, `XCOLLAR`, `YCOLLAR`, `ZCOLLAR`, `AT`, `BRG`, `DIP`, and so
  on) in the `datamine` folder under `outputs/interop/`, imported with the Drillhole Importer.
- In Datamine, a typical resource flow is desurvey (`HOLES3D` or `DESURV`), composite (`COMPDH`),
  statistics (`STATS`, `HISTOG`), variograms (`VGRAM`, `VARFIT`), a prototype block model (`PROTOM`),
  estimation (`ESTIMA` or `COKRIG`), swath plots (`SWATHPLT`) and tonnage-grade tables (`TONGRAD`).
  This is an outline from the process descriptions, not a tested script.
- Surpac strings can be read with `SUSTPE`; the repository's `.str` string files are therefore a
  reasonable route for wireframe sections.
- Back to GIS: perimeters (`SUPEST`), block model as CSV export, wireframes as DXF.

**Leapfrog Geo and Edge (Seequent).**
- Prepared: `leapfrog` CSV set under `outputs/interop/`; surfaces as GOCAD TSurf (`.ts`), which Leapfrog
  documents for import and export; the block-model CSV (centroid and size) for import with a text
  header or an embedded header.
- Geologist does: builds the geological model (surface types, fault system), composites
  (**Numeric Composites** and so on), then in Edge a domained estimation with variogram models,
  sample geometry and estimators, evaluated on a block model.
- Note: Leapfrog documents DXF mesh import as **Polyface** release 11/12; prefer TSurf. OMF is not
  listed on the supported-formats page that was checked; confirm with the vendor.
- Back to GIS: meshes as DXF, GOCAD or Surpac files; block model as CSV; vector data as shapefile.

**Micromine (Origin and Beyond).**
- Prepared: `micromine` CSV set under `outputs/interop/` (`HOLEID`, `EAST`, `NORTH`, `RL`, `DEPTH`, ...), DXF
  surfaces and the block CSV.
- Geologist does: builds the drillhole database, wireframes or implicit models, block model and
  estimate in Origin; design and scheduling live in Beyond.
- Back to GIS: DXF and CSV exports; Leapfrog lists Micromine `.dat` mesh files as import and export
  formats, which gives an indirect route.

**Vulcan, Isatis.neo and Supervisor.** Vulcan imports the same CSV and DXF material through its
own database and triangulation tools (not verified). Isatis.neo and Supervisor are geostatistics
tools: the composite CSV and the domain-coded composites from `pgm composite` and `pgm estimate`
are the natural input, and their outputs (variogram models, validation plots, grade-tonnage curves)
are what this repository's own variography and validation steps can be checked against.

What the **GIS engineer prepares** (data integrity, CRS, standards, exchange files, publication)
and what the **resource geologist does** (geological interpretation, domaining decisions, estimation
parameters, classification, sign-off by a Competent Person) are separate; this repository covers
the first completely and imitates the second only to show the method.

## 4. Capability comparison

**Open source is on par**
- **Data validation and curation.** Rules as tested code with an audit log, repeatable on every new batch.
- **Desurvey, compositing, capping.** Minimum curvature and length-weighted compositing are standard
  maths; tested against analytic and textbook references (`methodology.md` Section 3).
- **Kriging mathematics and variogram fitting.** The equations are the same; the repository checks
  weights, exactness and variance on hand-solved systems. (Equal maths does not mean equal
  acceptance; see below.)
- **GIS, CRS and cartography.** PROJ, GeoPackage, PostGIS and QGIS are at least as capable as the
  mining packages for datum handling and standards.
- **Reproducibility and CI.** A scripted pipeline with seeds, tests and a hosted report is easier to
  audit and rerun than a sequence of GUI actions.

**Open source is weaker**
- **Interactive wireframing and editing.** Section-by-section digitising, snapping, on-screen
  interpretation and fast re-interpretation when a hole arrives.
- **Implicit-model editing experience.** Interactive interpolants, contact-point and trend editing,
  structural data, fault networks and immediate visual feedback.
- **Mine design and scheduling.** Pit and underground design, haul roads and schedules. The
  repository has one illustrative RPEEE pit shell, unconstrained and constrained by the land-status
  layers (TD-001 resolved for RPEEE only, ADR-0027), and no design or schedule.
- **Certified or audited workflows.** Nothing here is independently audited.
- **Vendor support, training and a user community** at the site.
- **Competent Person and regulator acceptance.** Reporting under JORC 2012 or KCMI 2017 relies on
  tools and methods that the Competent Person and auditors know, can defend and that have a
  support trail.

**Why commercial tools remain the industry standard for reporting.** Companies, auditors and
lenders need a defensible, documented, supported toolchain; their staff and consultants already
know it; models move between teams in the same formats; and mine design, estimation and scheduling
sit in one environment. The repository does not argue against that. It argues that the data
preparation, checks and exchange around those tools can be automated, tested and made reproducible,
and that open tools make a useful cross-check of a result.

## 5. Learning plan (the author's interest, not a statement of proficiency)

| Package | First exercise, using this repository's synthetic data | Skill it transfers |
|---|---|---|
| Surpac | Load the Surpac CSV set; build the geological database; composite; model a few sections; fill a block model and compare with `pgm estimate` | Database integrity, compositing, sectional interpretation, block model |
| Datamine (Studio RM) | Import with the Drillhole Importer; run the desurvey, composite, variogram, prototype and estimation processes named in Section 3; compare swath plots with `outputs/estimation/swaths/` | Process-based workflow, scripting of repeatable runs |
| Leapfrog Geo and Edge | Import the CSV set (dip option ticked), model the stock as an intrusion and the dyke as a vein, build numeric composites, run a domained estimation, compare with the GemPy model and the kriged block model | Implicit modelling, domaining, estimators, geological-model comparison |
| Micromine | Build the drillhole database, run its validation, wireframe or implicit model, block model and estimate | Database workflow, wireframing |
| Isatis.neo and Supervisor | Re-fit the variograms and run neighbourhood analysis and validation on the domain composites, then compare with `outputs/estimation/variograms/` | Variography judgement, kriging neighbourhood analysis, top cuts |

Order: Leapfrog and Datamine first (they cover the steps closest to this repository), Surpac next,
then the geostatistics packages. Route: vendor training, official documentation and, where
available, academic or evaluation licences requested from the vendor. Success criterion: reproduce
the repository's validation numbers inside each package and explain every difference.

## 6. Limits of this document

- Vendor columns are drawn from public documentation read on 2026-12-10; menu names, process
  availability and file-format lists change with versions and licences.
- Where official documentation could not be reached (parts of the Surpac and Micromine help, which
  need a login or were not found), the cell is generic.
- Nothing here has been tested in a licensed package.

## 7. Sources (vendor documentation checked on 2026-12-10; drillhole dip conventions on 2026-12-11)

Datamine (Studio RM, EM, OP, Supervisor, Isatis.neo):
- Studio RM introduction: <https://docs.dataminesoftware.com/StudioRM/Latest/STUDIO_RM/Introduction.htm>
- Studio EM introduction: <https://docs.dataminesoftware.com/StudioEM/Latest/STUDIO_EM/Introduction.htm>
- Studio OP introduction: <https://docs.dataminesoftware.com/StudioOP/Latest/STUDIO_OP/Introduction.htm>
- Process tables (letters D, C, V, E, P, S, H, T): `https://docs.dataminesoftware.com/StudioRM/Latest/command_help/COMMAND TABLE_<letter>.htm`
  (`DESURV`; `COMPDH`, `COKRIG`; `VGRAM`, `VARFIT`, `VCONTOUR`, `VALIDA`; `ESTIMA`, `ESTIMATE`;
  `PROTOM`; `STATS`, `SWATHPLT`, `SUSTPE`, `SUPEST`, `SUDTTR`; `HOLES3D`, `HISTOG`; `TONGRAD`)
- Supervisor: <https://docs.dataminesoftware.com/Supervisor/Latest/B-Introduction-Topics/What-Is-Supervisor.htm>
- Isatis.neo: <https://docs.dataminesoftware.com/IsatisNeo/Latest/B-Introduction-Topics/Isatis.neo-Functionality.htm>

Seequent (Leapfrog Geo, Edge):
- Importing drilling data: <https://help.seequent.com/Geo/2025.3/en-GB/Content/drilling/import-drilling.htm>
- Processing drillhole data (composites): <https://help.seequent.com/Geo/5.1/en-GB/Content/drillholes/processing-drillholes.htm>
- Surface types: <https://help.seequent.com/Geo/5.0/en-GB/LeapfrogGeoSurfaceTypes.pdf>
- Numeric models: <https://help.seequent.com/Geo/5.1/en-GB/Content/interpolants/interpolants.htm>
- Leapfrog Edge: <https://help.seequent.com/Geo/2026.1/en-GB/Content/estimation/estimation.htm>
- Domained estimations: <https://help.seequent.com/Geo/2025.3/en-GB/Content/estimation/domained-estimations.htm>
- Variography: <https://help.seequent.com/Geo/5.1/en-GB/Content/estimation/variograms.htm>
- Meshes (import and export formats): <https://help.seequent.com/Geo/5.1/en-GB/Content/meshes/meshes.htm>
- Supported data types and formats: <https://www.seequent.com/help-support/supported-data-types-formats/leapfrog-geo>

Dip sign and field names of the drillhole CSV profiles (read 2026-12-11; the table and what is
unverified are in [`interoperability.md`](interoperability.md)):
- Datamine `HOLES3D` (collar `BHID, XCOLLAR, YCOLLAR, ZCOLLAR`, survey `BHID, AT, BRG, DIP`, `DIPMETH`): <https://docs.dataminesoftware.com/StudioUG/Latest/Process_Help_XML/holes3d.htm>
- Datamine Drillhole Importer, "Positive dip down": <https://docs.dataminesoftware.com/StudioEM/3.1/COMMON/DrillholeImporter-Desurvey.htm>
- Micromine drillhole survey file (negative inclination = down holes): <https://webhelp.micromine.com/mm/25.5/English/Content/mmdhole/IDH_DRILLHOLE_DATABASE_PROPERTIES3.htm>
- Micromine drillhole database (collar and survey file roles): <https://webhelp.micromine.com/mm/25.5/English/Content/mmdhole/IDH_DRILLHOLE_DATABASES.htm>
- Surpac: no official page stating the dip sign could be reached; unverified.

Others:
- GEOVIA Surpac product page: <https://www.3ds.com/products/geovia/surpac> (capabilities wording); Surpac brochure: <https://www.3ds.com/fileadmin/PRODUCTS-SERVICES/GEOVIA/PDF/brochure/GEOVIA-Surpac2019-Brochure.pdf> (compositing, variogram modelling, GSLIB interface)
- Maptek Vulcan block model overview: <https://help.maptek.com/vulcan/2025.1/Content/topics/Block/00Index/Block_Block_Overview.htm>; Univariate Estimation Editor: <https://help.maptek.com/vulcan/2025.1/Content/topics/Block/Grade_Estimation/Block_GradeEst_Univariate_Editor.htm>
- Micromine Origin and Beyond: <https://www.micromine.com/micromine-origin/> (capability wording); support centre: <https://micromine-origin-beyond.zendesk.com/hc/en-us/articles/54670181565209> (Block Model > Assign Blocks, composites) and <https://micromine-origin-beyond.zendesk.com/> (Vizex)
- Not verified against official documentation (secondary or vendor-reported only): Micromine drillhole
  database composition and validation tools, Vulcan implicit modelling and variogram analysis, any Surpac
  menu path.
