# ADR-0022: The variogram orientation is tested against the geology by cross-validation

Status: Accepted (2026-12-11) · Spec 004 AC71 · Adds to ADR-0008 (how the fans are computed is
unchanged; whether their orientation is used is now decided by cross-validation)

## Context

ADR-0008 orients every variogram by fans: the azimuth, plunge and rotation with the lowest mean
standardised variogram over the first 100 m. The fans are free to land anywhere, and on the
spec-003 data they put the stock's major axis east, plunging 60 degrees, while the stock itself is
elongated N315 and steep. A reviewer asked which is right, and why continuity runs where it does
relative to the stock. A fan minimum is also only as good as its contrast: a fan whose score
hardly changes with the angle has no preferred direction, and a fan with a flat bottom fixes no
angle within that bottom.

## Decision

**For each main domain, fit the Cu variogram twice and let leave-one-hole-out cross-validation
choose** (`compare_orientations.py`, settings `estimation.orientation.*`):

- **Candidates.** The fan orientation, and the geological orientation: azimuth 315, plunge 0,
  rotation 0 (the stock's elongation, flat), the prior.
- **Test.** Each hole is removed in turn and its composites are kriged at point support from the
  other holes, with the same search and neighbourhood as the estimate. Reported: mean error, RMSE,
  slope of the regression of true on estimated grade.
- **Rule.** The fan orientation is kept only if its model passes the fit acceptance of ADR-0008
  and its RMSE is at least 1 % lower (`rmse_tolerance: 0.01`); otherwise the geological one is
  used. A tie goes to the geology: an orientation that cross-validates no better is not evidence
  against the prior.
- **Weak and flat fans are reported, not hidden.** A fan whose score varies by less than 10 %
  over its angles has no clear minimum (`weak_contrast: 0.10`). The angles whose score lies within
  1 % of the lowest form the near-minimum span (`flat_tolerance: 0.01`); a span of 30 degrees or
  more is a flat bottom and that angle is reported as undetermined (`flat_span_deg: 30`).
- Gold follows the copper orientation of its domain, as before. A domain that borrows its model
  (ADR-0017) is not tested.
- The variogram files and figures are rewritten after the test, so they show the model that
  estimates.

## Result on the default data (`outputs/estimation/orientation_test.md`; integrated run of 2026-12-11)

| Domain | Fan orientation (az / plunge / rot) | Fan RMSE, slope | Geological RMSE, slope | Fan fit passes | Geological fit passes | Used |
|---|---|---|---|:--:|:--:|---|
| POR_HYP | 90 / 60 / 90 | 0.1674, 0.829 | 0.1662, 0.838 | yes | no (ranges at bounds) | geological (fan +0.7 %) |
| HALO_PROX | none passed | n/a | 0.0388, 0.935 | no | no (ranges at bounds) | geological |
| HALO_HYP | 150 / 30 / 90 | 0.0088, 0.778 | 0.0089, 0.759 | yes | yes | fan (-1.4 %) |
| SUPERGENE | 120 (flat sheet) | n/a | n/a | borrowed | borrowed | OXIDE model (ADR-0017) |

Fan contrasts: stock 11 % (horizontal), 14 % (vertical), 12 % (across); distal halo 20 %, 14 %,
23 %. No fan falls below 10 %, but the stock's vertical fan has a **flat bottom from 60 to 90
degrees**: the plunge of the stock's continuity is undetermined between 60 degrees and vertical.

## Reconciliation: why continuity runs where it does

The generator's own anisotropy is quoted here only to judge the result; it is never an input.
Its residual Cu field is longest vertically (180 m), then along N315 (150 m), shortest along
N045 (80 m), around a stock that is elongated N315 and whose axis drifts north-east by 0.10 m per
metre of depth.

- **Stock (POR_HYP).** In the geological frame the model is a nugget of 0.21, a short structure
  (0.64 of the sill) of 67 m along N315, 25 m along N045 and 84 m vertically, and a long structure
  (0.21) that is zonal along N045 (no range within the lags) and whose vertical range stops at its
  bound (412 m). (On the resource workstream's run, before the merge changed the survey data path,
  the long structure stopped at 227 m along N045 and the fan cross-validated 2.2 % worse.) The short structure
  ranks the axes as the stock does: longest vertically and along the elongation, shortest across
  it, the same order as the generator, at shorter ranges because the realistic nugget (AC75)
  takes a fifth of the sill and the rest is split into two structures. The long structure never
  reaches the sill across the stock or downwards within the lags: that is the decay of grade away
  from the core and with depth, longer than the data can resolve, so the fit fails the
  ranges-inside-bounds criterion of ADR-0008 (sill 1.05 and worst misfit 0.081 pass). The fan sees
  the same steep axis, but its horizontal azimuth (90) has the weakest contrast of its three fans,
  and its model cross-validates worse (RMSE +0.7 %, slope 0.829 against 0.838). The estimate uses
  the geological model. With the search radii clipped at 300 m, how far beyond its bound the long
  range really reaches hardly changes the kriging weights; the criterion failure is stated, not
  waived silently.
- **Proximal halo (HALO_PROX).** A shell at most 90 m thick around the stock. Most of its volume
  lies on the long north-east and south-west flanks, where the shell runs N315 and vertically and is
  thin along N045. The geological fit is long in the plane of the shell (455 m along N315, 487 m
  vertically, both at their bounds) and short across it (69 m): continuity follows the shell. No
  fan model passed the acceptance. The model that estimates fails the ranges-inside-bounds
  criterion, and cross-validates well (slope 0.935; the mean gate passes at +1.4 %).
- **Distal halo (HALO_HYP).** The fan's major axis, azimuth 150 plunging 30 (the same line as N330
  rising 30 degrees), is 15 degrees off the stock's elongation, with clear minima. Both candidate
  orientations put the long axis NW-SE, and they cross-validate within 1.4 %; the fan is kept by the
  rule. A single orientation for a shell that wraps around the stock is a compromise: at the NW and
  SE ends of the stock the shell runs N045 (TD-022, locally varying anisotropy).

## Consequences

- Continuity follows the stock geometry wherever the data can resolve it; the east-plunging fan
  axis of the earlier release is not used for the stock.
- Two of the models that estimate (POR_HYP Cu and Au, HALO_PROX Cu) fail one of the ADR-0008
  acceptance criteria, the range bound; `variogram_models.csv` and the figure titles say so.
  Cross-validation, not the fit criteria alone, decides the orientation.
- The stock plunge is undetermined between 60 degrees and vertical; a geological interpretation of
  the plunge would need oriented core or a better-resolved vertical variogram.
- The numbers above are those of the default run on 2026-12-11; the living values are in
  `orientation_test.md` and `orientation_test.csv` (ADR-0023).
