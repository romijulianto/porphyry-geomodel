# Spec 003: Practitioner-grade remediation (phase 2)

Status: Accepted (2026-12-10) · Extends specs 001 and 002 (AC1–AC24 still apply) · Owner: Romi Julianto

## 1. Why

An independent review by a principal resource geologist rated the repository 6/10 as evidence for
a GIS Senior Engineer role in Indonesian mineral exploration. Engineering scored high. The low
marks came from:

- the GIS, CRS and datum work;
- the Indonesian regulatory context;
- variography and resource-reporting practice;
- the realism of the synthetic deposit and of the database and QA/QC practice.

The obvious defects (location at sea, CRM precision, overclaims, red CI) are fixed separately. This
spec covers the practice gaps. The target is a re-review score of at least 8.5/10, measured by a new
blind review, not asserted.

Everything stays synthetic and fictional (ADR-0003). No commercial software is used or claimed.

## 2. Workstreams

The three workstreams run in parallel on separate branches. Integration then merges them,
regenerates every committed artefact and updates the shared documents:

- the README, CHANGELOG, `docs/limitations.md` and `docs/tech-debt.md`;
- the site;
- every figure under `docs/figures`.

| WS | Branch | Scope | ADR numbers reserved |
|---|---|---|---|
| A | `phase2/geostats` | Capping, compositing, variography, kriging neighbourhood, block support, validation, contact analysis, RPEEE pit shell, reporting | 0008–0010 |
| B | `phase2/gis-indonesia` | SRGI2013, vertical datum, scale factor, mine-grid fit, azimuth chain, legacy datums, WIUP-style permit and overlays, map furniture, magnetics, targeting validation | 0011–0013 |
| C | `phase2/data-realism` | Synthetic geology realism, downhole logging, extra assay and geotechnical tables, curation as a query register, acting QA/QC, Surpac DTM, interop checks | 0014–0016 |

## 3. Acceptance criteria

### Workstream A: geostatistics and reporting

| AC | Criterion |
|---|---|
| AC25 | **Capping.** A top-cut is chosen per domain and variable from a log-probability plot, CV and a metal-at-risk or cutting curve, not a fixed percentile. A table reports the cap, the number of samples cut and the metal removed (%). |
| AC26 | **Compositing.** The composite length is justified against sample length, block height and variogram lag. A composite-length distribution is reported. Short residual composites are weighted by length, or their treatment is stated and tested. |
| AC27 | **Downhole variogram.** A downhole variogram (pairs along the hole) fixes the nugget per domain. A domain whose duplicates show non-zero relative error does not get a zero nugget without a written reason. |
| AC28 | **Directional variography.** Orientation comes from a variogram map or fan, including plunge where supported. Lags stop at about half the domain extent. Experimental points are normalised (sill = 1) or normal-score. Each fit meets stated acceptance criteria shown on the figure. No range sits at a search bound. A thin weathering domain does not get a range larger than physically meaningful, or the domain uses an unfolded or dynamic-anisotropy reference. |
| AC29 | **Kriging neighbourhood analysis.** Parent-block size and search parameters come from KNA: slope of regression, kriging efficiency and weight of the mean across candidate blocks and sample counts. The parent block is about ⅓–½ of the drill spacing, unless KNA shows otherwise. Volume at contacts is handled by sub-blocks or volume proportions. Discretisation is chosen for the parent block. |
| AC30 | **Contact analysis.** Grade against distance to the POR/HALO contact is plotted. The hard-versus-soft boundary choice follows from it. The effect on the stock-domain bias is measured and reported. |
| AC31 | **Validation.** Swath plots use the NN or declustered reference, show informed blocks only and carry data-count bars. Truth for RMSE is block support (fine grid averaged to blocks). Leave-one-hole-out cross-validation is reported. |
| AC32 | **RPEEE.** A Lerchs-Grossmann-equivalent ultimate pit is solved as a maximum-closure problem with `scipy.sparse.csgraph.maximum_flow`. No new dependency. Inputs are illustrative economics with stated slope, price, cost and recovery assumptions. The resource is reported inside that shell. This resolves TD-001 for RPEEE purposes, but not as mine planning. |
| AC33 | **Reporting.** The cut-off is CuEq or NSR per metallurgical domain: oxide is not given flotation recovery, and supergene is treated separately. Classification is smoothed into contiguous volumes. Tonnage and grade are rounded to reflect uncertainty. The table keeps the synthetic, non-JORC/KCMI, no-Competent-Person labels. |

### Workstream B: GIS, CRS and Indonesian context

| AC | Criterion |
|---|---|
| AC34 | **Horizontal datum.** SRGI2013 is the project's horizontal datum for deliverables, with its EPSG codes checked in the pyproj database. The WGS 84 versus SRGI2013 difference at the site and the epoch question are documented with numbers. |
| AC35 | **Vertical datum.** It is explicit: ellipsoidal versus orthometric height, and the geoid used (EGM2008 through PROJ, or a documented reason for another). N at the site is reported, and InaGeoid2020 is documented as the national model, with its version checked. 3D layers use a compound CRS or carry the vertical datum in metadata. |
| AC36 | **Scale factor.** The combined scale factor (grid × elevation) at the site is computed with pyproj. The ground-versus-grid choice for the mine grid is stated with the size of its effect per km. |
| AC37 | **Mine grid.** The mine grid is derived by least-squares 2D Helmert (four parameters) from at least 3 control points surveyed in both systems. Residuals and RMS are reported and tested. The single-point definition remains only as the fitted result. |
| AC38 | **Azimuth chain.** Survey azimuths convert from instrument reading (magnetic or gyro true north) → true → UTM grid → mine grid. Declination is an input with its date and source recorded; grid convergence comes from pyproj. Tests use known values, and the magnetic-tool caveat in magnetite-rich porphyry is documented. |
| AC39 | **Legacy datums.** The legacy examples are relevant to the site: Gunung Segara and DGN95 for Kalimantan, TM-3 for BPN parcels, each with its EPSG code checked in pyproj, the operation used and its accuracy. The existing ID74 example stays as one case among them. |
| AC40 | **Permit polygon.** It follows WIUP/IUP practice: sides parallel to parallels and meridians, a vertex table in DMS on SRGI2013, and area in hectares. Any regulation is named only if confirmed on an official government source. Otherwise the wording is "per current ESDM rules (verify)". |
| AC41 | **Overlap analysis.** Synthetic overlays are labelled synthetic: forest-area status (including a PPKH-style borrow-use case), spatial plan zoning, a neighbouring permit and TM-3 land parcels. An overlap table gives hectares per category, and the permit map shows them. |
| AC42 | **Map furniture.** The A3 maps carry a declination and grid-convergence diagram with its date, and a topography/DEM source note. |
| AC43 | **Magnetics.** The magnetic layer uses an approach valid at low magnetic latitude: analytic signal or tilt derivative, or reduction to the equator. It is computed, not relabelled. |
| AC44 | **Targeting validation.** The AUC is reported with and without the drilling-derived contact layer. A success-rate curve and a spatial cross-validation (for example blocked folds) are reported. The README states which number is a consistency check. |

### Workstream C: data realism, database and QA/QC practice

| AC | Criterion |
|---|---|
| AC45 | **Lithology-bound grade.** Grade has a configurable contact behaviour at the porphyry contact: a step plus a gradational halo. Contact analysis (AC30) can therefore detect it. |
| AC46 | **Geology.** The deposit has at least two intrusive phases, with a late low-grade phase that dilutes grade. It also has a hydrothermal breccia body and one fault with offset. |
| AC47 | **Downhole logging.** Holes log alteration as potassic → phyllic → argillic zoning. Logging includes realistic misclassification near contacts at a configurable rate. The model-versus-log agreement is restated against true geology. |
| AC48 | **Weathering.** Weathering follows a flatter paleo-water-table surface. The supergene blanket is thinner and patchier, as suits a wet, rapidly eroding tropical arc. Topography has hundreds of metres of relief. In the leached and oxide zones Cu is decoupled from Au (Cu leached, Au residual). Target correlations are stated. |
| AC49 | **Extra tables.** New tables carry core recovery and RQD per run, measured density (Archimedes, wax-coated where porous), sequential copper (CuT, CuAS, CuCN) in oxide and supergene, and Mo and S. Assays carry lab method, certificate number and dates. Some holes have RC pre-collars, and core loss in the leached cap creates unsampled intervals. |
| AC50 | **Curation as a query register.** Curation never changes sampled interval lengths and never interpolates values. Each issue becomes a query with an owner and a status. The modelling dataset is a frozen, dated and versioned extract. Collar elevations are checked against the DTM, not against neighbouring collars. Holes without surveys use the planned orientation with a low-confidence flag that caps their classification. |
| AC51 | **QA/QC acts.** A failed batch flags its routine samples and produces a re-assay request list and an impact analysis. A contaminated blank triggers a check of the adjacent samples. In the generator, lab bias affects the whole batch. QC samples are numbered blind, in the routine sequence. There are three duplicate types (field, coarse, pulp) with their own thresholds. Moving-average bias charts per CRM and CRM-mislabel detection are added. |
| AC52 | **Surpac DTM.** The text DTM is written in the documented layout only if that layout is confirmed from an official source. Otherwise the file no longer uses the `.dtm` extension and the docs say why. |
| AC53 | **Interop checks.** They go beyond the repository's own reader: the ezdxf auditor for DXF, `omf` validation for OMF, and QGIS/GDAL reading DXF where available. Block-model CSVs carry origin, rotation, parent and sub-block size and code definitions in a header or a sidecar. |

### Integration and verification

| AC | Criterion |
|---|---|
| AC54 | **Merge and regenerate.** The three branches merge into `main`. The full pipeline runs on the default, ci-small and pages configs. Every committed figure, site asset and quoted number is regenerated or updated. README, CHANGELOG, limitations and tech-debt reflect the new state. |
| AC55 | **Gates.** All existing gates pass: ruff, format, mypy, import-linter, pytest with the coverage gate, standards check with 0 violations, and green CI including PostGIS. No new runtime dependency is added without the owner's confirmation. |
| AC56 | **Blind re-review.** A new reviewer with no access to earlier reviews or build instructions scores the repository with the same weighted rubric. Its score and findings are reported to the owner. If the score is below 8.5, the gaps it names drive one more iteration. |

## 4. Out of scope

- Real or proprietary data.
- Validation in licensed commercial software.
- Mine scheduling and production planning beyond the RPEEE shell.
- Claiming any software proficiency.
