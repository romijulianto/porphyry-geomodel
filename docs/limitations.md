# Limitations

Read this before relying on any number in the repository. The full method and the numbers are in
`methodology.md`; this page lists what the project does **not** show or does only partly. Open
work is tracked in `tech-debt.md` (the TD numbers below).

## What the data are

- **Synthetic data, fictional location.** The generator knows the true answer. Since phase 2 it
  also produces several features of real porphyry data: grade that steps at the stock contact, a
  late low-grade phase (`PO2`), a breccia (`BRX`), one normal fault, logging errors near contacts,
  alteration zoning, about 200 m of relief, a thin and patchy supergene blanket, RC pre-collars and
  core density, recovery and sequential-copper tables (ADR-0014 to ADR-0016). It is still simpler
  than a real deposit: one fault, no folding, no overprinting of several mineralising events.
  Good agreement with the truth shows that the workflow works, not that a real deposit would
  behave the same.
- **Not a resource statement.** The resource statement is illustrative. It is not JORC 2012 or
  KCMI 2017 compliant, and no Competent Person has signed it. It is reported inside one
  illustrative ultimate pit shell above a marginal NSR cut-off (ADR-0010), but prices, costs,
  payability, slope and flotation recoveries are assumed round numbers, not a study: no
  schedule, no discounting, no dilution or mining recovery, no metallurgical test work. The
  recovery of each block follows its sequential-copper ratios, but the hypogene is assumed
  primary sulphide without a sequential-copper assay. The
  densities are the mean of the synthetic core measurements per estimation domain (a domain with
  fewer than 30 measurements would keep an assumed density; on the default data every domain has
  enough, ADR-0017). Classification uses the hole count, the distance to the nearest composite
  against the first-structure variogram ellipsoid, the kriging efficiency and the slope of
  regression (ADR-0030), smoothed into contiguous volumes, and is capped at Inferred within 70 m of
  the two holes without a downhole survey. Figures are rounded to two significant figures (tonnes, NSR, contained metal) and two
  decimals (grades). Do not use any figure for an investment or reporting decision.
- **The constrained shell is a screening, not mine planning (ADR-0027).** The statement is
  reported inside the shell constrained by the permit, protection forest, river buffer and
  neighbouring IUP. Each constraint forbids whole 30 m pit columns; there is no setback beyond the
  layers themselves, no pit design (ramps, berms, haul roads), no waste dump or stockpile
  footprint, and no study of a river diversion, although the river buffer is the constraint that
  halves the shell on the default data. The 90 m width of the river buffer is illustrative, not
  taken from a regulation. Land parcels and the limited production forest that still needs a PPKH
  are assumed obtainable, which is an assumption, not a legal opinion. The shell cannot leave the
  block-model extent, so the protection forest and the neighbouring permit, which lie outside it,
  are never tested (TD-027).
- **Public regional data** (USGS OFR 2008-1155, Natural Earth) are context only and come with
  their own accuracy limits; see `data/external/SOURCES.md`.

## Geological model

- **Modelled units (TD-011, ADR-0014).** GemPy models the stock, the host contact and the dyke
  only. The late phase `PO2` and the breccia `BRX` are logged but modelled and estimated as part of
  the stock (`POR`), so the block model shows neither the dilution of `PO2` nor the enrichment of
  `BRX`, and the stock domain mixes three grade populations (stock correlation with the true
  grade 0.52 at block support).
- **The fault is not a GemPy fault object.** The contact picks are unfaulted, modelled and
  refaulted; the fault does not displace the stock in the model. Its plane is interpreted from
  the broken core and the offset host contact (ADR-0024), never taken from the generator; on
  synthetic core it lands within a degree and a metre of the true plane, closer than real core
  would allow. The accuracy within 50 m of the fault drops 1-2 points for a plane 10 degrees,
  25 m or 15 m of throw off (`fault_sensitivity.md`).
- **Sliver filter.** Contact picks ignore logged runs thinner than 4 m
  (`modelling.model.pick_min_run_m`). It removes logging slivers near contacts but can also absorb
  a real thin unit.
- **Stock over-extension (TD-007).** The modelled stock is larger than the true one (precision
  0.75, recall 0.98 against the true geometry), so blocks that are host rock in the truth are
  estimated as stock, the richest domain. In the stock the kriged mean is 0.315 % Cu against a true
  0.262 % (about 20 % high; NN 0.329). The mean gate (ADR-0007) compares OK with NN, both of which
  inherit the domain model, so it **passes while the bias exists**: it tests the estimator, not
  the geology. Only the comparison with the generator's truth reveals it. The cause is geometric;
  no boundary rule repairs stock volume far from any contact. A stock F1 gate (0.80 on the
  default data, measured 0.85) now fails a regression of the stock geometry; it is set from the
  current result, not as a quality target.
- **Topography.** The ground surface of the model is the project DTM (ADR-0028), 0.60 m RMSE from
  the true ground (24.1 m when it was interpolated from the 120 collars, ADR-0028). The DTM is synthetic and
  shares the generator's ground plus a smooth 1.2 m error: it carries none of the faults of a real
  DEM (vegetation and building bias, voids, a vertical datum to reconcile, a resolution such as
  DEMNAS's 0.27 arc-second), so the 0.60 m says the workflow uses a DTM correctly, not how well a
  real DEM would do (TD-028). The collars check it to 0.78 m RMS; the top metre or two of a few
  holes now lies above the modelled ground.

## Estimation

- **Top-cut and nugget are evidence-based, but on synthetic evidence.** The top-cut per domain
  comes from the log-probability plot and a decile check (ADR-0008); the nugget from the downhole
  correlogram, never below the measurement error shown by the field duplicates. Both follow from
  the generator's grade populations and its duplicate noise.
- **Trend in the halo (TD-006, TD-022).** A proximal halo within 90 m of the stock is split off
  (spec 004 AC70): the distal halo is now nearly stationary, but the proximal shell keeps a
  gradient, and one variogram orientation per domain cannot follow a shell that wraps around the
  stock. Universal kriging, a distance-to-stock covariate or locally varying anisotropy is the
  next step.
- **The realistic nugget is an assumption.** The generator's Cu nugget (about 0.12-0.29 of the
  variance at 4 m in the stock and the halo) sits in an assumed 10-35 % range; no published range
  for a comparable deposit was verified.
- **Variogram models at their range bound.** The stock (Cu and Au) and proximal Cu models fail the
  ranges-inside-bounds criterion of ADR-0008; cross-validation chose them over a stock fan model
  that passes and cross-validates worse (ADR-0022). The plunge of the stock's continuity is
  undetermined between 60 degrees and vertical.
- **No grade below the drilling; the Inferred stock is the less certain grade (TD-023, ADR-0026,
  ADR-0030).** Blocks more than 45 m below the deepest composite of their domain are not estimated,
  and stock blocks with no stock composite within 45 m (half the 90 m drill spacing) keep their
  grade but carry no class (ADR-0026, 9,275 estimated sub-blocks). Under the spacing rule the
  remaining Inferred stock was the deepest stock, +33 % against the truth. Since ADR-0030 Inferred
  is decided by the variogram and the kriging efficiency: 2.8 Mt of the 31 Mt statement, all of it
  stock between the holes with a mean Cu kriging efficiency of 0.13 (Indicated 0.60), overestimated
  by 7 % (Indicated +2 %). It grades above Indicated (0.36 against 0.21 % Cu) because the stock
  carries both the grade and the shortest continuity, while Indicated also holds the lower-grade
  halo near the stock (35 % of it is stock); read it as a less certain grade that needs infill drilling, not as
  a better one. The thresholds are set from the variograms and the KNA, not fitted to the truth
  (TD-032).
- **Variogram axes and the package export (ADR-0030, TD-031).** Each structure is reported with
  its ranges ordered major >= semi-major >= minor and its axes as trend / plunge; a zonal axis
  carries a declared 10 km cap (4.5 % below a true zonal model at the 300 m search reach). The
  Datamine form of `variogram_export.csv` follows the vendor's documented fields and rotation
  convention; the Leapfrog Edge pitch and the Isatis convention could not be verified from
  official pages and are given generically. Nothing was typed into a licensed package.
- **Borrowed variogram models (ADR-0017).** A domain too sparse to fit its own model (the
  supergene blanket on the default data) borrows the model of the best-drilled domain of the same
  geometry, with its sill rescaled to its own variance. The borrowed model was accepted on the
  donor, not on the borrower.
- **Supergene mean gate on fragile ground (TD-017).** On the integrated default run of spec 005 the
  supergene estimate passes the 5 % gate (-1.7 % Cu, -0.6 % Au against the NN mean; -1.4 % and
  -1.2 % on the spec-004 data); on the spec-003 data it missed (-6.2 %, -7.2 %) with the same model
  and search. It rests on 86 composites in 38 holes, so another
  seed or a few holes could move it back outside. The secondary-sulphide class carries 0.79 Mt of the
  31 Mt statement (default run of spec 005, 2026-12-11).
- **Two contacts are profiled.** The stock / proximal-halo contact is hard and the proximal /
  distal one soft on the evidence of their grade profiles (ADR-0009); the weathering boundaries and
  the dyke are hard by assumption.
- **Estimation support (TD-015, ADR-0009).** Grades are kriged once per parent cell (20 x 20 x 10 m,
  chosen by the kriging neighbourhood analysis) and the 10 m sub-blocks inherit the parent estimate
  of their domain: a sub-block at a contact has no estimate of its own. At typical distances from
  the holes the kriging efficiency of that block is only 0.13; the classification, not the block
  size, carries those blocks. No change-of-support correction to a selective mining unit and no
  conditional simulation (TD-002): the grade-tonnage curve is a curve of estimated blocks.
- **IDW matches OK on the error against the truth** (+1.2 % Cu and +0.8 % Au RMSE over all
  domains on the integrated default run of spec 005). OK is kept for
  its kriging variance, slope of regression and kriging efficiency, which drive the classification,
  not for a lower error.
- **Percentile caps in the composite file (TD-016).** `pgm composite` still writes 99.5th-percentile
  capped columns for display; estimation does not use them.
- **Small configurations warn.** `configs/ci-small.yaml` (16 holes) is a smoke test: several
  domains miss the mean gate and OK does not beat NN for every element there. Read its numbers as
  a check that the pipeline runs, not as an estimate.
- **Desurvey (AC5).** The minimum-curvature desurvey is tested against analytic arcs, an
  independent textbook implementation and numerical integration. **No published numeric worked
  example was found and verified**, so the acceptance criterion as worded in the spec is met by
  the analytic and textbook checks. This is recorded as a deviation.

## Data management and QA/QC

- **Assumed duplicate thresholds (TD-014).** The precision limits per duplicate type (field 20 %,
  coarse reject 10 %, pulp 5 % at the 90th percentile) are common-practice values set in the
  configuration, not derived from a laboratory's own precision study.
- **The assay store is a model of the laboratory, not a laboratory export (TD-033, TD-034).**
  Re-assay, umpire and lab-repeat results are the clean value times a lognormal error with a stated
  scatter, the same for every grade; the original results carry only the batch bias and no random
  laboratory noise (precision is seen in the QC duplicates); umpire batches have no CRMs; QC inserts
  stay in their own table. A re-assay is an accepted one when its own batch passes the CRM control
  and its value is usable, nothing more.
- **Umpire limits are assumed alert levels.** The check judges the routine laboratory against a
  second one with a bias of 5 %, a HARD p90 of 10 % and an RMA slope within 0.05 of 1. They are not a
  standard and no laboratory study stands behind them. An umpire result never replaces an original
  in the best value; if the two laboratories disagree, the report says so and a person decides.
- **Queries are raised, not answered.** Curation keeps every hole and writes each treatment as a
  query with an owner (`outputs/curation/queries.csv`); the re-assay requests and open queries have
  no laboratory or geologist behind them, so they stay open in every run.

## Targeting

- **The prospectivity AUC is a consistency check, not a blind test.** The surface data and the
  truth footprint come from the same synthetic geometry, and the contact layer is built from the
  drilling. The AUC is therefore reported with every layer, without the drilling-derived contact
  layer, and under blocked spatial cross-validation (`outputs/targets/targeting_report.md`,
  `docs/targeting.md`).
- **The AUC rests on few positive cells (TD-026, ADR-0025).** The default AUC is 0.983 with 18
  positive cells; the 95 % block-bootstrap interval is 0.969 to 0.996, and the four spatial folds
  hold 3, 3, 10 and 2 positives. Soil alone is gridded; rock chips are posted, not pooled.
- **The magnetic sources are illustrative** (ADR-0020). The synthetic total field is
  forward-modelled in the WMM-2025 field of the site (inclination -18.999 deg, 42080 nT), but the
  susceptibility contrasts of the core, the phyllic ring and the dyke are invented values, and
  remanence is ignored. The targeting uses the analytic signal because reduction to the pole is
  unstable at low latitude (ADR-0013).

## Interoperability

- **Exports are verified by self round trip only (TD-008).** The repository's own writers are read
  back by its own readers. No file (Surpac `.str` and the repository's own `.tri` triangle table,
  OMF, DXF, GOCAD TSurf, drillhole and block CSV) has been opened in Leapfrog, Micromine, Datamine
  or Surpac; the formats follow their public documentation and are intended for import, not
  verified there (`interoperability.md`).
- **Dip sign: Surpac is unverified (TD-008, ADR-0025).** Datamine and Micromine follow their
  documented convention; Surpac's dip sign and field names could not be confirmed from an official
  page, so check one hole on import (`interoperability.md`).
- **No Surpac DTM is written.** Its file layout could not be confirmed from an official source
  (ADR-0015); the surfaces go out as `.str` strings plus the `.tri` table, and as DXF and TSurf.
- **Mine-grid constraint layers and DTM (TD-029, ADR-0029).** They are read back by ezdxf, GDAL/OGR,
  the `omf` package and GDAL through rasterio where such a reader exists; the GOCAD PLine and
  Surpac-style layouts (and how a package marks a closed string) are unverified and covered by this
  repository's reader only. The DTM TIN is a uniform decimation (its largest difference from the
  10 m grid is stated in `dtm.json`), the ASCII grid has no `.prj`, and the terrain is synthetic.
  The published PROJ pipeline is this repository's own fitted transformation, not an independent
  determination of the grid. Vendor setup notes cover Micromine, Datamine Studio EM and Leapfrog
  Geo from pages read on 2026-12-11; Surpac is unverified, and nothing was run in any package.

## QGIS deliverables

- **Built and checked with QGIS 4.2.3 only (TD-025).** A project saved by QGIS 4 may not open in
  QGIS 3.x. The `.qgz`, the Processing model and the renders are rebuilt by hand with a local QGIS
  after a pipeline run (`gis/qgis/README.md`).
- **Cartographic conventions are the project's own (TD-035, ADR-0032).** The sheets use standard
  print scales, a UTM grid with a DMS graticule, a title block and DejaVu Sans; they follow no
  agency template, and the QGIS layouts were not opened on another machine (font substitution
  untested).
- **3D figures: oblique orthographic views (TD-036).** The orthographic figures have a true scale
  bar in the image plane and state the foreshortening of each axis; the perspective figures and the
  web viewer are indicative in scale.

## CRS and geodesy

- **Static datum, epoch not applied (TD-012, ADR-0020).** The project CRS is SRGI2013 / UTM zone
  50S (EPSG:9490), ITRF2008 at epoch 2012.0. PROJ applies static operations, and its WGS 84 route
  passes through a null step: its 0.18 m shift is a routing artefact below the route's 1.2 m
  stated accuracy. The physical difference, plate motion since 2012.0, is 0.469 m at the survey
  epoch from the rigid Sunda plate of ITRF2008-PMM; it is quantified in
  `outputs/crs/geodesy_report.md`, not applied, and there is no adjustment to national control.
- **Round trips are consistency checks.** Forward-then-inverse transformations agree to far
  below a millimetre, which shows the code is consistent, not that positions are accurate. One
  independent check exists: a hand-coded transverse Mercator agrees with PROJ to below a
  micrometre, which checks the projection call, not the datum. No published control was used.
- **EGM2008 stands in for InaGeoid2020.** Heights are orthometric above EGM2008 through a committed
  grid crop; the national geoid is not distributed through PROJ, and the difference between the
  two is not quantified.
- **Legacy datums are a demonstration.** The legacy collar coordinates are made up; the quoted
  operation accuracies come from the PROJ database, not from a survey. The Gunung Segara operation
  is used outside its EPSG area of use, and says so.
- **Mine grid and azimuths.** The mine-grid transformation is a Helmert fit to synthetic control
  points (ADR-0012); its residuals and standard errors (scale 4.1 ppm, rotation 0.85 arc-sec)
  describe those points, not a real survey.
- **Survey delivery (ADR-0021).** Collars are delivered on SRGI2013 with ellipsoidal heights and
  readings in their instrument's north, and are converted on load. The GNSS fixes carry no
  simulated position error and no epoch is applied (TD-020). The magnetic QC cannot see a
  disturbance at right angles to the field (three stations, up to 0.96 deg on the default data),
  and survey dates before 2025.0 use a declination extrapolated backwards from WMM-2025 (TD-021).
- **TM-3 parcel areas** stay on the TM-3 grid: the TM-3 point scale is not applied to them.
- **The location and the permit are fictional.** The mine grid is anchored at an arbitrary position
  on land in the interior of Borneo (Central Kalimantan), chosen for its UTM zone and so the whole
  footprint plus a 25 km buffer is on land (guarded by
  `tests/integration/gis/test_location_on_land.py`). The point lies in the Barito Basin, a
  sedimentary basin: geologically implausible for a porphyry (`docs/indonesian-data-sources.md`). The
  permit follows WIUP/IUP practice in form only (ADR-0013); the protection-forest overlay encodes
  the open-pit prohibition of UU 41/1999 Pasal 38(4) (ADR-0020); its boundary and every overlay
  (forest status, spatial plan, neighbouring permit, land parcels) are invented and are not a
  statement about any real tenement, forest area or community. Any overlap is coincidental.
  Regional layers show real public deposits only for context.
- **Maps** are for illustration: the A3 layouts show the cartographic elements a permit or
  planning map needs, but they are not a regulatory submission.

## Database and field data

- **PostGIS is verified in CI only (TD-013).** The schema and loader, including the registration
  of EPSG:9490 in `spatial_ref_sys` when the PostGIS build lacks it, the SRGI2013 geometry columns
  and the phase-2 tables, are tested against a PostGIS service container in the `postgis` job of
  GitHub Actions; they were not run on the author's machine (no local containers). Without
  `PGM_POSTGIS_URL` those tests are skipped. Key, foreign-key, `CHECK` and overlap rules are also
  checked without a database by `tests/integration/gis/test_constraint_parity.py`, and duplicate
  keys by `pgm standards check` (`STD-PK`).
- **QField / field data**: a QField template and validating import, not field-tested. The workflow
  and the template are real, but the "returned from the field" sample is generated by
  `pgm field template` (54 records, 12 invalid on purpose); no mobile device or live field
  programme was used.

## Web delivery

- The 3D viewer needs WebGL and loads three.js from a CDN; the web map loads MapLibre GL JS from a
  CDN and OpenStreetMap raster tiles. Both need internet access. A dependency-free fallback
  viewer is included.
- Meshes are decimated for size; the viewer is for orientation, not for measurement.
- The hosted site is built from the default run, the same run the README and the methodology
  quote; every page names the configuration it was built from (`publish.md`).

## Deferred work

See `tech-debt.md`.
