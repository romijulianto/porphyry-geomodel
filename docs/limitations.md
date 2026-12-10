# Limitations

Read this before relying on any number in the repository. The full method and the numbers are in
`methodology.md`; this page lists what the project does **not** show or does only partly.

## What the data are

- **Synthetic data, fictional location.** The generator knows the true answer; real deposits have
  structure it does not (faulting, folding, irregular contacts, sample-support effects, mixed
  populations). Good agreement with the truth shows that the workflow works, not that a real
  deposit would behave the same.
- **Not a resource statement.** The resource table is illustrative. It is not JORC 2012 or
  KCMI 2017 compliant, no Competent Person has signed it, and it has no density measurements, no
  metallurgy and no economic assessment. It is not constrained by a pit shell or any other test of
  reasonable prospects for eventual economic extraction (RPEEE); pit optimisation is deferred
  (TD-001). Figures are shown rounded (three significant figures, grades to two decimals). The classification uses sample spacing and slope of
  regression only. Do not use any figure for an investment or reporting decision.
- **Public regional data** (USGS OFR 2008-1155, Natural Earth) are context only and come with
  their own accuracy limits; see `data/external/SOURCES.md`.

## Geological model and estimation

- **POR_HYP positive bias from stock over-extension.** The implicit model over-extends the
  porphyry stock (precision 0.77, recall 0.88 against the true geometry), so some blocks that are
  host rock in the truth are estimated as stock, the richest domain. The estimates in the stock
  are about 16 % above the true mean (OK 0.356 and NN 0.361 against 0.306 % Cu). The AC9 mean gate
  (ADR-0007) compares OK with NN, both of which inherit the domain model, so it **passes while the
  bias exists**: it tests the estimator, not the geology. Only the comparison with the generator's
  truth reveals it.
- **Trend-dominated variograms.** In the halo and weathering domains the experimental variograms
  are dominated by a smooth trend (grade decays away from the stock): fitted ranges sit at or near
  the 500 m search bound with zero nugget. Universal kriging, a distance-to-stock covariate or a
  normal-score transform with a non-stationary model is the next step. Cell declustering is
  unreliable on thin shells and is kept as a diagnostic only.
- **Hard domain boundaries** are assumed; no contact analysis was run.
- **No change-of-support correction.** OK estimates are smooth; the grade-tonnage curve is a curve
  of estimated blocks, not of selective mining units. No conditional simulation (TD-002).
- **Desurvey (AC5).** The minimum-curvature desurvey is tested against analytic arcs, an
  independent textbook implementation and numerical integration. **No published numeric worked
  example was found and verified**, so the acceptance criterion as worded in the spec is met by
  the analytic and textbook checks. This is recorded as a deviation.

## Targeting

- **The prospectivity AUC is a consistency check, not a blind test.** The surface data and the
  truth footprint come from the same synthetic geometry, and the contact layer is built from the
  drilling. The AUC is therefore reported twice: with every layer and without the drilling-derived
  contact layer (`outputs/targets/targeting_report.md`, `docs/targeting.md`).

## Interoperability

- **Surpac DTM caveat.** The project writes a text string/DTM pair that follows the publicly
  described layout. It is covered by a round-trip test but **has not been validated in Surpac**, and
  nothing here asserts how Surpac stores its own files. Use DXF or GOCAD TSurf if the import fails.
- **Exports are verified by self round trip only.** The repository's own writers are read back by
  its own readers. No file has been opened in Leapfrog, Micromine, Datamine or Surpac; the formats
  follow their public documentation and are intended for import, not verified there
  (`interoperability.md`).

## CRS and GIS

- **Legacy datum is a demonstration only.** The `dh_legacycollar_pt` layer and the datum chain
  (a legacy national datum to WGS 84 / UTM 50S) show how a transformation is chosen and its
  accuracy is recorded. The legacy coordinates are made up for the demonstration; the quoted
  operation accuracy comes from the PROJ database, not from a survey.
- **The location is fictional.** The mine grid is anchored at an arbitrary UTM position on land in
  the interior of Borneo (Central Kalimantan), chosen so the whole footprint plus a 25 km buffer is
  on land (guarded by `tests/integration/gis/test_location_on_land.py`); it is not a statement
  about any real tenement, forest area or community, and any overlap is coincidental. The permit
  boundary is invented. Regional layers show real public deposits only for context.
- **Maps** are for illustration: the A3 layouts show the cartographic elements a permit or
  planning map needs, but they are not a regulatory submission.

## Database and field data

- **PostGIS is verified in CI only.** The schema and loader are tested against a PostGIS service
  container in the `postgis` job of GitHub Actions (the CI badge shows its current status); they
  were not run on the author's machine (no local containers). Without `PGM_POSTGIS_URL` those tests
  are skipped. Key, foreign-key, `CHECK` and overlap rules are also checked without a database by
  `tests/integration/gis/test_constraint_parity.py`, and duplicate keys by `pgm standards check`
  (`STD-PK`).
- **QField / field data**: a QField template and validating import, not field-tested. The workflow and the template are real, but the "returned from the field" sample is generated by `pgm field template` (54 records, 12 invalid on purpose); no mobile device or live field programme was used.

## Web delivery

- The 3D viewer needs WebGL and loads three.js from a CDN; the web map loads MapLibre GL JS from a
  CDN and OpenStreetMap raster tiles. Both need internet access. A dependency-free fallback
  viewer is included.
- Meshes are decimated for size; the viewer is for orientation, not for measurement.

## Deferred work

See `tech-debt.md`.
