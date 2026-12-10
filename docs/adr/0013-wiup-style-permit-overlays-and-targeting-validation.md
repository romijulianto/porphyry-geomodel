# ADR-0013: WIUP-style permit, synthetic overlays, low-latitude magnetics and targeting validation

Status: Accepted (2026-12-10) · Adds to ADR-0005

## Context

A permit in Indonesia is a polygon with sides along parallels and meridians, quoted by corner
coordinates, whose area is reported in hectares and which has to be checked against forest-area
status, the spatial plan, neighbouring permits and land parcels. The magnetic data of the
project were simulated as a symmetric anomaly, which is not what the field does at this magnetic
latitude, and the targeting AUC (0.990, with and without the drilling-derived contact layer) had
never been challenged.

## Decision

- **Permit:** rectilinear on SRGI2013, corners in DMS (`gis.permit.vertices_dms`), edges
  densified along the graticule, area geodesic in hectares (484.10 ha) beside the UTM grid area
  (+0.051 %). The only regulation named is PP 96/2021, confirmed at `peraturan.bpk.go.id`;
  format questions say "per current ESDM rules (verify)".
- **Overlays** are synthetic and labelled so: forest-area status (with a PPKH-style borrow-use
  case), an RTRW-style spatial plan, a neighbouring permit and TM-3 land parcels (reprojected
  from EPSG:23837). They are GeoPackage layers `land_*_pl` plus `permit_overlap_tbl`
  (hectares per class, computed with shapely, measured on the ellipsoid), new code lists in the
  standards, and layers on the web map. Zones of one kind do not overlap, so classes add up
  to the permit area.
- **Magnetics:** the generator forward-models the induced anomaly of a thin source layer in the
  Fourier domain at the configured field direction (inclination -26 deg, illustrative), so
  the total field is a dipole with a trough on the south side. The targeting uses the **analytic
  signal** computed from the gridded field (and the tilt derivative is written next to it),
  because reduction to the pole is unstable at low latitude. The raw TMI ramp stays available
  by configuration and scores 0.559 alone against 0.980 for the analytic signal.
- **Validation:** the targeting report adds a layer ablation (AUC alone and without each layer),
  the success-rate curve, and a blocked spatial cross-validation (whole 100 m squares held out,
  the squares of the compact footprint dealt to different folds, an optional buffer) of the
  expert-weight model and of a ridge logistic model fitted on the other blocks, each with and
  without the contact layer. The report states in words whether the contact layer contributes.

## Consequences

The 0.990 headline is replaced by 0.982 (0.978 without the contact layer). The contact layer
adds +0.003 AUC, correlates +0.90 with the geochemical layer and alone scores 0.986: it is
redundant here, not wrong. The dyke-trend layer lowers the AUC slightly (0.984 without it). The
cross-validation is limited by a 4 ha footprint and by surface data that share the geometry of
the truth, so it measures stability of a consistency check, not skill on a blind deposit.
