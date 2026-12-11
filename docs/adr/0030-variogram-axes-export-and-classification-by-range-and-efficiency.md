# ADR-0030: Variogram axes ordered by range, a finite zonal cap, package export, and classification by first-structure range and kriging efficiency

Status: Accepted (2026-12-11) · Spec 005 AC94-AC96 · Refines ADR-0008 (a zonal structure now
carries a finite declared range), ADR-0022 (the tested orientation is kept; its axes are now
reported by range) and the classification of `methodology.md` Section 9; keeps ADR-0026 (stock
intercept support) unchanged

## Context

A third review found two faults in the estimate's geostatistics.

1. **The variogram axes were mislabelled.** Every structure of a nested model was fitted in one
   frame (the azimuth / plunge / rotation of the orientation test, ADR-0022), and its three ranges
   were written in the order of that frame's axes under the names major, semi-major and minor. In
   the stock (Cu) the first structure read 67 / 25 / 84 m and the second 103 / inf / 412 m: the
   "minor" range was the longest of each. The orientation columns described the frame, not the
   continuity. Zonal structures were written with an infinite range, which no package accepts as a
   typed parameter and which the reader cannot check.
2. **The classification did not follow the data's ability to estimate.** Indicated needed three
   holes within 70 m (mean distance to the nearest sample of the three nearest holes) and a slope of
   regression of 0.5. On the integrated run about 98 % of the statement was Indicated at about
   90 m drill spacing, while the stock's first-structure ranges are 25 to 84 m and the kriging
   neighbourhood analysis puts the kriging efficiency at typical positions between the holes near
   0.13 (spec 004 AC74). The rule was a spacing rule that the variogram and the kriging statistics
   did not inform.

## Decision

### Axes and the export (AC94)

- **Principal form per structure.** Each structure is reported with its ranges sorted (major >=
  semi-major >= minor) and its axes re-labelled to match, each axis as a trend / plunge pointing
  down, plus the azimuth / plunge / rotation of that ordering in the project's own convention and
  the dip, dip azimuth and pitch of the plane of its major and semi-major axes. Re-labelling is
  exact: the covariance does not change, so nothing is re-fitted. `variogram_models.csv`, the
  figures and the CLI use this form; the frame of the fit is kept in `frame_*` columns.
- **One rotation per model for package export.** Datamine (and, as far as its help shows, Leapfrog
  Edge) types one rotation per variogram model. The export orders the shared frame by the
  **dominant structure** (the largest sill) and writes every structure's ranges along those axes.
  This is exact too, because every structure was fitted in that frame; where another structure
  ranks the same axes differently (the stock Cu long structure), the CSV says so
  (`own_order_differs`).
- **A zonal range is a finite declared cap**, `estimation.variography.zonal_range_m` = 10,000 m,
  flagged as zonal (`zonal_axes`) and not tested against the range bound. A spherical structure
  with a 10 km range keeps 95.5 % of its covariance at the 300 m search reach (departure 4.5 %,
  computed by `zonal_departure`), and 10,000 m is the value of the zonal example in the Datamine
  variogram help. The cap must exceed `max_range_m`; the settings refuse a smaller one.
- **Conventions stated, verified where possible.** `variogram_export.md` gives the fields of a
  Datamine variogram model file (VREFNUM, VANGLE1-3, VAXIS1-3, NUGGET, STn, STnPAR1-4: ranges
  along the rotated X, Y, Z and the sill), with rotations about Z, then the new X, then the new Y
  (VAXIS 3, 1, 2), each clockwise when viewed along the positive axis towards the origin. Checked
  on 2026-12-11 against:
  - https://docs.dataminesoftware.com/StudioRM/Latest/STUDIO_RM/Grade%20Estimation%20Variograms.htm
  - https://docs.dataminesoftware.com/StudioRM/2.0/STUDIO_RM/Grade%20Estimation%20Search%20Volume%20Introduction.htm

  The export's angles were checked against an independent implementation of that documented
  rotation. **Leapfrog Edge** help (https://help.seequent.com, Geo 5.1 variograms, Geo 6.0
  ellipsoid widget) names dip, dip azimuth and pitch and major / semi-major / minor ranges, but did
  not define the pitch reference or sense on the pages reached: the export gives a generic dip /
  dip azimuth / pitch (pitch of the major axis from the strike, dip azimuth - 90, toward down-dip)
  and marks it **unverified for Leapfrog Edge**. No official Isatis documentation was reached:
  **unverified for Isatis**. Nothing was opened in a licensed package.

### Classification (AC95)

Per estimated block, on Cu at the support of the estimate:

| Class | Rule (all must hold) | Basis (variogram and KNA, not the truth) |
|---|---|---|
| Inferred | at least 2 holes in the neighbourhood; nearest composite within 90 m (3D) | one nominal drill spacing; beyond the longest stock first-structure range (84 m) only the long structure links a block to the data |
| Indicated | Inferred, and the nearest composite inside the domain's first-structure Cu ellipsoid (reduced distance <= 1; a single-structure model takes 2/3 of its ranges, where a spherical structure has reached about 85 % of its sill; a zonal axis keeps its cap) | the structure that carries most of the short-scale continuity |
| | kriging efficiency >= 0.30 | half the KNA well-informed efficiency of the chosen parent (0.578 / 2 = 0.29) |
| | slope of regression >= 0.60 | the KNA slope at typical positions between the holes (0.604) |
| Measured | not assigned (`measured_max_range_ratio` 0) | no grade-control drilling and no reconciliation |

The classes nest: a block beyond the Inferred limit is never Indicated. The ADR-0026 stock support
rule (45 m), the low-confidence cap near holes without a survey and the majority-filter smoothing
(two passes) are unchanged and still applied after the smoothing. The estimate stores `cu_ke`,
`nearest_m` and `range_ratio` per block, and the report gives the mean efficiency and nearest
distance per class. The thresholds are settings (`estimation.resource.*`); the former
`indicated_max_distance_m`, `inferred_max_distance_m` and `measured_max_distance_m` keys are
refused, so an old configuration fails loudly instead of being ignored. The truth is read only
afterwards, to report the bias of each class.

## Consequences

Measured on the default run of 2026-12-11 against the run before this decision (same data, same
orientation test, same neighbourhood):

- **Variograms.** Every model now reads in its principal form; the stock Cu model is 0.63 (84 /
  67 / 25 m; major vertical, minor N045) + 0.21 (cap / 412 / 103 m; major N045 zonal). The finite
  cap moved three fits slightly (stock Au first structure 80 / 75 / 27 to 79 / 75 / 26 m; stock Cu
  sills 0.637 / 0.209 to 0.635 / 0.212; oxide Au long structure 489 to 493 m) and nothing else.
  The estimate's error against the truth is unchanged at the reported precision (Cu RMSE OK 0.0454,
  NN 0.0669, IDW 0.0459; stock 0.1575), and every mean gate passes as before.
- **Classes.** Over every estimated block: Indicated 460 Mt, Inferred 481 Mt, Unclassified 125 Mt
  (405, 624 and 37 Mt before). In the stock 32 % Indicated, 33 % Inferred, 36 % Unclassified (59 %,
  4 %, 37 % before). The stock carries the shortest continuity and a nugget of 0.21, so its
  efficiency between 90 m holes is low even near a hole; the halo gains Indicated tonnes.
- **Statement** (inside the same kind of shell, NSR cut-off US$9/t): Indicated 48 Mt at 0.23 %
  Cu, 0.23 g/t Au; Inferred 9.1 Mt at 0.36 % Cu, 0.33 g/t Au; total 57 Mt at 0.25 % Cu (before:
  56 Mt Indicated at 0.25 %, 1.4 Mt Inferred at 0.18 %; total 57 Mt at 0.25 %). Indicated falls
  from 98 % to 84 % of the statement. **Inferred now grades above Indicated**: 99 % of it is stock
  with the nearest composite 28 m away (Indicated 22 m) but a mean efficiency of 0.14 (Indicated
  0.59). The report says so instead of blaming projection below the drilling.
- **Bias per class against the truth** (parent cells, measured afterwards): all domains Indicated
  +3 % and Inferred +4 % Cu (+2 % and +6 % before); stock Indicated +2 % and Inferred +7 % (+3 % and
  +33 % before). Gold: stock Indicated +2.8 %, Inferred +9.9 % (+4.5 % and +35.7 % before).
- The overall stock overestimate (TD-007) and the deep-stock bias (TD-023) are not changed by a
  classification; they are now spread over both classes. TD-031 (export checked against
  documentation only) and TD-032 (thresholds are judgement anchored on the KNA) stay open.
- Every statement keeps its labels: synthetic data, illustrative, not JORC 2012 or KCMI 2017
  compliant, no Competent Person.

## Alternatives considered

- **Re-fit each structure with its own rotation.** Exact principal forms are already obtained by
  re-labelling; a per-structure rotation would also need a fitter change and a new validation
  baseline, and the target packages type one rotation per model.
- **Keep the infinite range and let the export write a large number.** The number would then be
  undocumented and different in each export; a stated cap with its departure at the search reach
  is checkable.
- **Thresholds tuned on the truth.** Rejected: the truth is the validation, not a calibration
  source. The thresholds were set from the variograms and the KNA before the truth was read.
- **Kriging variance or a conditional-simulation confidence interval.** The variance alone ignores
  the block variance; simulation is TD-002.
