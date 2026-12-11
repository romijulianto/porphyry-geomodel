# Spec 004: Second remediation iteration (phase 3)

Status: Accepted (2026-12-11) · Extends specs 001 to 003 (AC1–AC56 still apply) · Owner: Romi Julianto

## 1. Why

AC56 asked for a blind re-review after phase 2. The second independent AI reviewer rated the
repository **7/10** as evidence for a GIS Senior Engineer role, with a weighted rubric total of
**7.5**. That is below the 8.5 target, so AC56 calls for one more iteration on the gaps the reviewer
named.

Engineering, disclosure and the geodesy details scored well. The gaps are:

- **The database is a mirror, not a spatial database.** PostGIS holds DDL and loaded rows. It has
  no spatial SQL, no QA/QC tables and no roles, and about half of the layers never reach it.
- **The CRS chain is not in the data path.** Surveys and collars carry no instrument, north
  reference, datum, epoch or accuracy, and one geodesy statement mixes a PROJ routing artefact
  with a physical effect.
- **Validation of the database is circular.** The validator has one rule per injected defect type,
  so "all injected defects detected" proves little.
- **Resource-geology practice still has catches:**
  - high grade extrapolated below the drilling, and Inferred grading above Indicated;
  - no proximal-halo sub-domain;
  - variogram orientation not reconciled with the geology;
  - sequential copper generated but not used;
  - the model is given the generator's own fault plane;
  - the site landing page and the report come from a different run than the README.
- **Desktop GIS and interop.** There is no desktop-GIS deliverable, and one package-specific
  drillhole profile probably writes the dip with the wrong sign.
- **Indonesian practice.** It lacks pointers to the real national layer sources and reporting
  standards. One protected-forest rule is stated too strongly.

The target is still a blind re-review score of at least 8.5/10, measured, not asserted. Everything
stays synthetic and fictional (ADR-0003). No commercial software is used or claimed.

## 2. Workstreams

Four workstreams run in parallel on separate branches from `main`. Integration merges them,
regenerates every committed artefact and updates the shared documents.

| WS | Branch | Scope | ADRs reserved | TDs reserved |
|---|---|---|---|---|
| D | `phase3/database` | PostGIS as a spatial database, schema tightening, validator rules, blind defect set, CI hygiene | 0018–0019 | TD-018–019 |
| E | `phase3/geodesy-data-path` | Survey and collar metadata in the data path, geodesy corrections, magnetic field from WMM, Indonesian practice pointers | 0020–0021 | TD-020–021 |
| F | `phase3/resource-geology` | Extrapolation control, proximal halo, orientation test, sequential Cu, fault, neighbourhood, stock metrics, generator nugget, one run per page, estimation figures | 0022–0024 | TD-022–024 |
| G | `phase3/gis-deliverables` | QGIS project and atlas, Processing model, interop conventions, 3D figure cartography, targeting statistics | 0025–0026 | TD-025–026 |

## 3. Acceptance criteria

### Workstream D: database and engineering

| AC | Criterion |
|---|---|
| AC57 | **Spatial SQL.** `sql/postgis/` holds views or functions for at least these four: the permit overlap in hectares on the geography type; collars outside the permit; composites within a given 3D distance of the modelled stock; QC failures by batch. Each one is tested in the `postgis` CI job against the result the Python pipeline computes for the same data. |
| AC58 | **Complete load.** PostGIS has tables for QC samples, CRMs, curation queries and extract versions. Every GeoPackage layer is either loaded or named in an explicit skip list with a reason. The loader fails on a layer it does not know. |
| AC59 | **Roles and audit.** There are a read-only role and an editor role, and audit columns (created and updated, at and by) are maintained by a trigger. The CI job tests both: the read role cannot write, and an update sets the audit columns. |
| AC60 | **Schema tightening.** Collars are `PointZ`. Status and flag columns are constrained by CHECK or by a foreign key to a code table. Assays carry the detection limit, unit and laboratory. Density intervals cannot overlap. The EPSG:9490 definition states its datum step explicitly. |
| AC61 | **Validator coverage.** New rules cover: survey sanity (dogleg severity, azimuth jumps, dip outside the planned envelope, a station deeper than the hole), assay range and unit sanity, date logic, sample-length outliers, recovery and density bounds, and collars outside the permit. |
| AC62 | **Blind defect set.** A second defect injector, with its own seed and its own catalogue, includes defect types that the validator rules were not written against. Recall and false positives on it are reported as measured, without tuning the rules to it afterwards. |
| AC63 | **CI hygiene.** Third-party actions are pinned by commit SHA. Coverage of `infrastructure/` is reported, not gated. If notebooks with outputs can be published on the site without a new dependency, publish them; otherwise record the item in TD-004. |

### Workstream E: geodesy, survey data path and Indonesian practice

| AC | Criterion |
|---|---|
| AC64 | **Survey metadata.** The survey table carries `instrument`, `north_ref` (MAG, TRUE, GRID or MINE), `survey_date` and `declination_applied`. The generator writes raw readings in the instrument's own reference: magnetic readings, with stations disturbed by magnetite flagged, and gyro readings. On load, they are converted to the mine grid through `AzimuthChain`. Tests use known values. |
| AC65 | **Collar metadata.** Collars carry `survey_method`, SRGI2013 UTM 50S coordinates as the primary position, ellipsoidal height, epoch and accuracy. The mine-grid position is derived through the fitted Helmert transformation, and the orthometric height through the geoid. Tests use known values. |
| AC66 | **Geodesy corrections.** The WGS 84 versus SRGI2013 explanation states that PROJ's static route passes through a null step and that its shift is below the route's own accuracy. The physical difference is plate motion since 2012.0, quantified from a cited velocity source. No sum of an artefact and a physical effect remains. The Helmert scale and rotation are quoted with their standard errors. Invertibility checks are described as consistency checks, not accuracy checks. At least one independent check (a second tool or published control) is added, or its absence is stated. |
| AC67 | **Magnetic field.** The inclination and total field come from the same WMM query that gives the declination, and the magnetic forward model uses them. |
| AC68 | **Indonesian practice.** The protected-forest overlay rule says open-pit mining is prohibited, with the article cited after checking it at an official or primary source. A table lists where the real layers come from: permits, forest status, land parcels, base maps, national DEM, with official sources and URLs that were checked. Reporting standards (KCMI, SNI, ministerial decrees) are named only after they are verified at an official source. The location's geological implausibility is disclosed. |

### Workstream F: resource geology

| AC | Criterion |
|---|---|
| AC69 | **Extrapolation control.** Every block carries a distance-below-data attribute. No block is estimated, or classed above Inferred, beyond a stated limit below the deepest composite in its domain. The grade of each class is reported by depth band, and any case where Inferred grades above Indicated is explained in the text. |
| AC70 | **Proximal halo.** A proximal-halo sub-domain (a stated distance from the stock contact) is defined from the contact profile, with the boundary type chosen from the evidence. The reduction in halo trend is shown. |
| AC71 | **Orientation test.** For each main domain, the fan orientation and the geological orientation are compared by leave-one-hole-out cross-validation, and the choice follows that evidence. The reconciliation with the stock geometry is written down. |
| AC72 | **Sequential copper.** CuAS/CuT and CuCN/CuT define metallurgical domains or scale recovery per block, and the statement uses that. |
| AC73 | **Fault.** The model is not given the generator's fault plane. It uses a fault interpreted from the data or deliberately perturbed, and the sensitivity of the agreement metrics to the fault position is reported. The wording in the docs and the code matches the practice. |
| AC74 | **Neighbourhood and headline metrics.** The minimum number of samples exceeds the maximum per hole. KNA figures label which test positions each panel uses, and the parent sweep also runs at typical positions. Stock-only metrics (r, bias, precision, recall, F1 or IoU) stand next to the all-domain headline. A stock F1 or IoU gate joins the accuracy gate. The comparison with IDW is stated. |
| AC75 | **Generator realism.** The Cu nugget in the synthetic field is in a realistic range for porphyry copper (a stated fraction of the sill, with its source), or the smoothness is disclosed with its effect on the validation statistics. |
| AC76 | **One run per page, and figures.** The site and the hosted report are built from the same run as the README numbers, or show both runs side by side with gate status. The grade-tonnage curve uses the NSR or CuEq basis of the statement. The compositing text matches the code. The choice of wax coating does not depend on the measured density. Estimation figures have readable labels, correct units and a colour ramp that shows the grade range. Accepted ADRs whose figures are stale get a pointer through a superseding ADR. |

### Workstream G: GIS deliverables and interop

| AC | Criterion |
|---|---|
| AC77 | **QGIS project.** A `.qgz` project reads the pipeline's GeoPackage by relative path, with styled layers, an A3 layout and an atlas per drill target. A script builds it with the locally installed QGIS (PyQGIS). The repository's own runtime gets no new dependency. The rendered layout is committed. A CI test checks the project's layer sources and its layout. |
| AC78 | **Processing model and equivalence.** A QGIS Processing model computes the permit overlap. A short note gives the ArcGIS Pro equivalent of each step, without claiming its use. |
| AC79 | **Interop conventions.** For each package-specific drillhole profile, the dip sign and the field names are checked against vendor documentation, with the source and the date recorded. The profiles follow what is confirmed. What cannot be confirmed is stated, not guessed. Export formats are counted honestly: formats, plus header profiles of one format. |
| AC80 | **3D figure cartography.** 3D views carry a scale bar, a north arrow and mine-grid axis labels. Drillholes are coloured by grade with a ramp that shows the grade range, or the captions say what is shown. |
| AC81 | **Targeting statistics.** Soils are gridded alone and rock chips are posted, not pooled. The AUC is reported with a bootstrap confidence interval, and the number of positive cells is stated. |

### Integration and review

| AC | Criterion |
|---|---|
| AC82 | **Merge, regenerate, gates.** The four branches merge into `main`. The pipeline runs on every config, figures and documents are regenerated, and every AC55 gate passes, including green CI with the PostGIS job. No new runtime dependency is added without the owner's confirmation. |
| AC83 | **Blind re-review.** A new reviewer with no access to earlier reviews or build instructions scores the repository with the same weighted rubric, and the score is reported to the owner. |

## 4. Out of scope

Same as spec 003: real or proprietary data, validation in licensed commercial software, mine
scheduling, and any claim of software proficiency.

## 5. Status at integration (2026-12-11)

Checked on `main` after the four merges and the integration fixes (ADR-0026), on the default
configuration unless stated. Numbers: `docs/methodology.md`, `docs/data-quality.md`,
`docs/targeting.md`, `docs/geodesy.md`.

| AC | Status | Evidence or open point |
|---|---|---|
| AC57 | Met | `sql/postgis/views.sql` and `functions.sql`: permit overlap in ha on geography, collars outside the permit, composites near the stock TIN, QC failures by batch; each compared with the Python result in the `postgis` CI job |
| AC58 | Met | QC, CRM, query-register, extract and extract-table tables; every GeoPackage layer loaded or in `SKIPPED_LAYERS` with a reason; `UnknownLayerError` on an unknown layer |
| AC59 | Met | `geodb_reader` and `geodb_editor` roles and an audit trigger, both tested live in CI |
| AC60 | Met | Collars in `dh_collar_pt3d` as `PointZ` with the orthometric elevation in Z (`ck_collar_z`, ADR-0026); 14 code tables and CHECK constraints; assay detection limit, unit and laboratory; 5 exclusion constraints, density included; EPSG:9490 with an explicit null datum step |
| AC61 | Met | Plausibility rules (`validation.*`); the survey rules compare mine-grid azimuths, so readings in different north references are never mixed (ADR-0026) |
| AC62 | Met | Independent injector on the delivered schema: 61 of 87 defects found (70 %), 0 false positives, baseline 0; seed 91 gives the same split; the 7 types without a rule are never found (TD-018) |
| AC63 | Met | Actions pinned by SHA; infrastructure coverage reported, not gated; executed notebooks published by `pgm notebooks` in `pages.yml` (`continue-on-error`) |
| AC64 | Met | `instrument`, `north_ref`, `survey_date`, `declination_applied` and the magnetic field in `survey.csv`; `AzimuthChain` on load; 47 magnetite-disturbed stations, 44 interpolated with a curation query each |
| AC65 | Met | SRGI2013 / UTM 50S fix, ellipsoidal height, epoch, method and accuracy in `collar.csv`; mine grid by the fitted Helmert, RL by h - N on load (`GeoreferenceMissingError` without them) |
| AC66 | Met | Null-step PROJ route (0.183 m, route accuracy 1.2 m); Sunda plate motion 0.469 m from a cited velocity; Helmert scale 1.0001765 +/- 4.1 ppm; round trips called consistency checks; independent Kruger TM check. The ID74 29.96 m (grid shift) against 29.04 m (datum shift) is explained (geodesy Section 7, ADR-0026) |
| AC67 | Met | WMM-2025 inclination -18.999 deg and total field 42080 nT drive the forward model; targeting uses the analytic signal of that field |
| AC68 | Met | `OPEN_PIT_PROHIBITED` for protection forest with UU 41/1999 Pasal 38 ayat (4); real-layer sources table and the geological implausibility in `docs/indonesian-data-sources.md` |
| AC69 | Met | `below_data_m` with a 45 m limit; grade by class and depth band; the intercept-support rule (ADR-0026) leaves 9,275 stock sub-blocks unclassified and Inferred no longer grades above Indicated. Open: Inferred stock still +33 % against the truth (TD-023) |
| AC70 | Met | `HALO_PROX` split at 90 m from the contact profile; halo trend reduction shown (`halo_report.md`) |
| AC71 | Met | Fan and geological orientations compared by leave-one-hole-out cross-validation per domain; the choice follows it (ADR-0022) |
| AC72 | Met | Copper recovery per block from sequential copper; statement and NSR on that basis |
| AC73 | Met | Fault interpreted from the data (dip 70.5 deg toward N45, throw 34.4 m) with a sensitivity table (ADR-0024); the stock TIN comes from that model |
| AC74 | Met | `min_samples` 5 above `max_per_hole` 4; KNA at typical positions; stock F1 0.849 against the 0.80 gate (ci-small 0.517 against 0.48); OK, NN and IDW compared |
| AC75 | Met, range assumed | Generator nugget raised (`grade.nugget_sd` 0.35); the 10-35 % range is an assumption, no published range verified (`docs/limitations.md`) |
| AC76 | Met | Pages builds from `configs/default.yaml`; every page and both notebook pages name their run; NSR grade-tonnage curve; wax by weathering; figures regenerated; ADR-0023 points to stale figures |
| AC77 | Met | `gis/qgis/porphyry_geomodel.qgz` rebuilt headless with QGIS 4.2.3 on `dh_collar_pt3d`; renders committed; stdlib CI test |
| AC78 | Met | `permit_overlap_ha.model3`; largest difference with the pipeline 0.0005 ha; ArcGIS Pro equivalents without a claim of use |
| AC79 | Met | Datamine positive down and Micromine, Leapfrog negative down, with sources and dates; Surpac stated as unverified; 6 formats plus 4 header profiles |
| AC80 | Met | Scale bar, north arrow, mine-grid axes and log grade classes on the 3D figures |
| AC81 | Met | Soil gridded alone, rock chips posted; AUC 0.983, block-bootstrap 95 % interval 0.969 to 0.996, 18 positive cells |
| AC82 | Met | Four `--no-ff` merges (af72b53, 31b40b6, 3a81b75, 7cb975a) and the integration fixes (ADR-0026); `data/raw` regenerated (byte-identical); every `pgm` step of the default and ci-small runs exits 0; standards check 0 violations (38 layers); figures, QGIS outputs and documents regenerated. ruff, format, mypy, import-linter pass; locally 872 tests pass (2 PostGIS skipped without a database), coverage of domain and application 98 % (gate 85 %). CI run 48678155720 on 52ee498 (`phase3/integration`) green: 870 passed with the coverage gate at 98 %, and 20 live PostGIS tests passed, none skipped. No new runtime dependency |
| AC83 | Met: 7/10, below target | The blind AI re-review on 5df2f32 scored 7/10 (weighted 7.9); its gaps drive the next iteration |
