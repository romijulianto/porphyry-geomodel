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
  densities are the mean of the synthetic core measurements per estimation domain (a domain with
  fewer than 30 measurements would keep an assumed density; on the default data every domain has
  enough, ADR-0017). Classification uses drill spacing and slope of regression, smoothed into
  contiguous volumes, and is capped at Inferred within 70 m of the two holes without a downhole
  survey. Figures are rounded to two significant figures (tonnes, NSR, contained metal) and two
  decimals (grades). Do not use any figure for an investment or reporting decision.
- **Public regional data** (USGS OFR 2008-1155, Natural Earth) are context only and come with
  their own accuracy limits; see `data/external/SOURCES.md`.

## Geological model

- **Modelled units (TD-011, ADR-0014).** GemPy models the stock, the host contact and the dyke
  only. The late phase `PO2` and the breccia `BRX` are logged but modelled and estimated as part of
  the stock (`POR`), so the block model shows neither the dilution of `PO2` nor the enrichment of
  `BRX`, and the stock domain mixes three grade populations (stock correlation with the true
  grade 0.55 at block support).
- **The fault is not a GemPy fault object.** The contact picks are unfaulted, modelled and
  refaulted; the fault does not displace the stock in the model.
- **Sliver filter.** Contact picks ignore logged runs thinner than 4 m
  (`modelling.model.pick_min_run_m`). It removes logging slivers near contacts but can also absorb
  a real thin unit.
- **Stock over-extension (TD-007).** The modelled stock is larger than the true one (precision
  0.75, recall 0.98 against the true geometry), so blocks that are host rock in the truth are
  estimated as stock, the richest domain. In the stock the kriged mean is 0.317 % Cu against a true
  0.267 % (about 19 % high; NN 0.324). The mean gate (ADR-0007) compares OK with NN, both of which
  inherit the domain model, so it **passes while the bias exists**: it tests the estimator, not
  the geology. Only the comparison with the generator's truth reveals it. The cause is geometric;
  no boundary rule repairs stock volume far from any contact.
- **Topography.** 120 collars constrain a ridge-and-valley surface only loosely: the modelled
  topography differs from the true one by 24.1 m RMSE.

## Estimation

- **Top-cut and nugget are evidence-based, but on synthetic evidence.** The top-cut per domain
  comes from the log-probability plot and a decile check (ADR-0008); the nugget from the downhole
  correlogram, never below the measurement error shown by the field duplicates. Both follow from
  the generator's grade populations and its duplicate noise.
- **Trend in the halo (TD-006).** The standardised variograms, the direction fans and the unfolding
  of the thin sheets removed the ranges at the search bound, but the halo major range still
  carries part of the decay of grade away from the stock. Universal kriging or a distance-to-stock
  covariate is the next step.
- **Borrowed variogram models (ADR-0017).** A domain too sparse to fit its own model (the
  supergene blanket on the default data) borrows the model of the best-drilled domain of the same
  geometry, with its sill rescaled to its own variance. The borrowed model was accepted on the
  donor, not on the borrower.
- **Supergene mean gate missed (TD-017).** On the default data the supergene estimate is 6.2 %
  (Cu) and 7.2 % (Au) below the NN mean, outside the 5 % gate. No principled change of nugget,
  neighbourhood, search or orientation brings it inside; two isolated composites own about a third
  of the volume as NN polygons. OK is closer to the truth than NN. The gate is not loosened; the
  miss is reported as a warning. The supergene carries 0.82 Mt of the 78 Mt statement.
- **Contact analysis covers one contact.** Only the stock/halo contact is profiled (ADR-0009); on
  the default data its grade step makes the boundary hard. The weathering boundaries and the dyke
  are hard by assumption.
- **Estimation support (TD-015, ADR-0009).** Grades are kriged once per parent cell (20 x 20 x 10 m,
  chosen by the kriging neighbourhood analysis) and the 10 m sub-blocks inherit the parent estimate
  of their domain: a sub-block at a contact has no estimate of its own. No change-of-support
  correction to a selective mining unit and no conditional simulation (TD-002): the
  grade-tonnage curve is a curve of estimated blocks.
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
- **Queries are raised, not answered.** Curation keeps every hole and writes each treatment as a
  query with an owner (`outputs/curation/queries.csv`); the re-assay requests and open queries have
  no laboratory or geologist behind them, so they stay open in every run.

## Targeting

- **The prospectivity AUC is a consistency check, not a blind test.** The surface data and the
  truth footprint come from the same synthetic geometry, and the contact layer is built from the
  drilling. The AUC is therefore reported with every layer, without the drilling-derived contact
  layer, and under blocked spatial cross-validation (`outputs/targets/targeting_report.md`,
  `docs/targeting.md`).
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
- **No Surpac DTM is written.** Its file layout could not be confirmed from an official source
  (ADR-0015); the surfaces go out as `.str` strings plus the `.tri` table, and as DXF and TSurf.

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
- The hosted site is built from `configs/pages.yaml`, a coarser configuration, so its numbers
  differ from the default run (`publish.md`).

## Deferred work

See `tech-debt.md`.
