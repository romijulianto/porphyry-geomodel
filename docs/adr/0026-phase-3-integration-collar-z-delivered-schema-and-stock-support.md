# ADR-0026: Phase-3 integration: collar Z, the delivered schema in validation, stock intercept support

Status: Accepted (2026-12-11) · Spec 004 AC82 · Refines ADR-0018 (collar `PointZ`), ADR-0019 (blind
set), ADR-0021 (delivered collar and survey) and ADR-0025 (QGIS deliverables) · Addresses TD-023

## Context

The four phase-3 workstreams branched from the same commit and passed their gates alone: database
(ADR-0018, ADR-0019), geodesy and the survey data path (ADR-0020, ADR-0021), resource geology
(ADR-0022 to ADR-0024) and GIS deliverables (ADR-0025). Merging them exposed places where they did
not yet work together:

1. **Collar Z.** The database made the collar a `PointZ` with `ck_collar_z` tying Z to
   `elevation_m`. The survey workstream now delivers the collar as an SRGI2013 / UTM 50S fix with
   an ellipsoidal height, and derives the mine grid and the RL on load. Which height goes in Z had
   to be decided once.
2. **The validator and the blind set were written against the old raw schema** (mine-grid collar,
   `z_rl`, mine-grid azimuths). The delivered schema has none of these: collars carry the fix and
   the ellipsoidal height, and each survey station carries its reading in its instrument's own
   north. A rule comparing raw azimuths across stations would compare magnetic with true or grid
   north, and the injector could not find the columns it corrupted.
3. **Constraints and code lists.** The new survey and collar columns, the curation's new survey
   `source` values and the renamed overlay status `OPEN_PIT_PROHIBITED` were not in the database
   workstream's CHECKs and code tables.
4. **Query register.** The survey workstream's two new curation queries (interpolated and planned
   azimuths of magnetically disturbed stations) had to reach the register table.
5. **Stock TIN.** `composites_near_stock` measures distance to the stock TIN; the resource
   workstream replaced the generator's fault with a fault interpreted from the data.
6. **QGIS.** The QGIS project and the overlap comparison were built on `dh_collar_pt` and the old
   status `NOT_PERMITTED`.
7. **Inferred stock bias (TD-023).** On the merged default run the Inferred stock blocks graded
   +57 % above the true field (0.188 % Cu true), against +4 % for Indicated.
8. **Two ID74 shifts.** The CRS report quoted 29.96 m and the geodesy legacy table 29.04 m for the
   same legacy datum.
9. **Targeting magnetics.** The analytic-signal ramp of the magnetic evidence (0.3 to 1.5 nT/m)
   was set on the earlier magnetics; the survey workstream replaced them with a forward model
   driven by the WMM inclination and total field.

## Decision

1. **Z is the orthometric height after curation.** The collar geometry is X, Y = the delivered
   SRGI2013 fix and Z = `elevation_m` (H above EGM2008), the vertical datum of the traces,
   composites and stock TIN, so `ck_collar_z` stays as it is. The ellipsoidal height, the geoid
   undulation, the epoch and both accuracies are attributes, and the RL stays `rl_m`.
2. **Validation runs on the delivered schema.** The validator reads the raw tables through the
   same repository as the pipeline, which converts every reading to the mine grid with the
   azimuth chain; the survey rules (azimuth jump, dogleg) therefore compare mine-grid azimuths
   only. A guard test fails if a rule compares readings in two north references. The blind
   injector corrupts what is delivered: the collar defects act on the SRGI2013 fix and the
   ellipsoidal height, the survey defects on the reading in its own north. One defect type comes
   with the new schema, `height_without_geoid` (an ellipsoidal height delivered as if
   orthometric), and no rule was written for it.
3. **The database accepts the delivered columns and the curation values.** Three code tables
   (`std_survey_method`, `std_north_ref`, `std_survey_instrument`), the survey source values
   `azimuth_interpolated` and `azimuth_planned`, and `OPEN_PIT_PROHIBITED` in
   `permit_overlap_tbl`, each checked by the parity test that reads `schema.sql`.
4. **The register carries the magnetic queries** with owner `survey`, which the table's CHECK
   accepts; a test loads them into `dh_query_tbl`.
5. **The stock TIN comes from the model with the interpreted fault.** The GeoPackage layer
   `geol_stock_tin_pl3d` is built from `outputs/model/surfaces/stock_contact.npz`, which the model
   step writes with the derived fault; the end-to-end test checks both. The PostGIS CI job loads a
   stand-in dome built from the generator's parameters, so the live SQL test proves the query,
   not the model.
6. **QGIS follows the renames**: `dh_collar_pt3d`, the forest class labelled "open-pit mining
   prohibited", and an overlap comparison that prints the status of each overlay.
7. **A stock block needs a drilled stock intercept within half the drill spacing to carry a
   class.** A diagnosis against the truth (used to measure, never as an input) showed the bias is
   mostly geometric: 31 % of the Inferred stock sub-blocks lie outside the true stock and carry
   +316 %, while those inside carry +22 %. There the modelled stock outline runs beyond the drilled
   stock intercepts, and the block takes the stock grade into ground no hole has shown to be
   stock. A block of a support domain (default the stock, `POR_HYP`) keeps its estimate but is
   Unclassified when no composite of its own domain lies within 45 m in 3D: half the 90 m
   nominal drill spacing, the same limit the project already applies below the data (AC69). The
   cap is applied before and after the class smoothing. Settings:
   `estimation.resource.support_max_distance_m` (null disables it) and `support_domains`.
8. **ID74: two quantities, both kept.** 29.04 m is the datum shift (geographic coordinates read
   as SRGI2013, both projected on WGS 84); 29.96 m is the grid shift a user makes by reading
   legacy grid numbers as SRGI2013 grid numbers, which adds the difference from projecting on the
   Indonesian National Spheroid (a = 6,378,160 m) instead of WGS 84, about 1.1 m at a site some
   230 km from the central meridian. The CRS report now names its number a grid shift and points
   to the datum shift (`docs/geodesy.md` Section 7).
9. **The analytic-signal ramp stays.** On the merged default data the analytic signal runs from
   0.004 to 1.81 nT/m: 21 % of the cells lie above the 0.3 nT/m floor and 1.9 % above the
   1.5 nT/m ceiling, so the ramp neither saturates nor stays empty, and the magnetic layer alone
   scores an AUC of 0.985. No parameter changed.

## How the support rule was chosen

Three candidates were measured on the default run, in this order, all using only the drilling:

| Candidate | Inferred stock bias | Inferred stock sub-blocks kept |
|---|---:|---:|
| None (merged run) | +57 % | 9,480 |
| A stock intercept within one drill spacing (90 m), chosen first | +48 % | 8,418 |
| At least three holes for Inferred | +56 % | 9,245 |
| A stock intercept within half the drill spacing (45 m), as below the data | +23 % (estimated afterwards, without re-smoothing) | 2,264 |

The 90 m rule was chosen before measuring and did not address the bias. The 45 m rule was taken
next because it is the project's existing extrapolation limit, not because it scored best; no
other distance was tried. In the pipeline, where the cap also shapes the class smoothing, the
stock Inferred bias falls from +57 % to +33 % and the Indicated stock bias from +4 % to +3 %
(figures at the time of writing; the living values are in `validation_report.md`).

## Consequences

- The stock Inferred tonnage falls sharply and the remaining Inferred stock is still biased high:
  the rule removes the outline the drilling does not support, not the bias of the deepest stock
  where the grade falls with depth (TD-023 stays open for that part).
- The rule needs no truth and no new dependency; the distance is a stated fraction of the drill
  spacing that a reviewer can change in the configuration.
- The blind-set recall is measured on the delivered schema and is not comparable one for one with
  the figure of ADR-0019 (one more type, different columns).
- Results are quoted at the time of writing; the living numbers are in the generated reports
  (ADR-0023).
