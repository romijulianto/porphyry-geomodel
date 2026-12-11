# ADR-0028: The project DTM is the ground surface of the geological model

Status: Accepted (2026-12-11) · Spec 005 AC84 · Changes the ground surface of the geological model
(its modelled units: ADR-0014) · Related: ADR-0026 (collar Z), ADR-0027 (constrained shell)

## Context

The geological model drew its ground surface by interpolating the 120 collar elevations with a
thin-plate spline (`RbfSurface`). On the ridge-and-valley terrain of the synthetic prospect (about
200 m of relief) that surface was 24.1 m RMSE from the true ground. Air and rock are split on it,
the weathering bases hang from it, and the block model, the pit shell and the statement inherit
the error. Yet the project already holds a DTM: curation checks every collar elevation against it.
A geologist would not interpolate 120 points when a terrain model of the whole area exists.

The synthetic DTM stands in for DEMNAS or a lidar survey (`docs/indonesian-data-sources.md`): the
true ground plus a smooth error of up to 1.2 m (`SyntheticDtm`).

## Decision

1. **The DTM draws the ground; the collars check it.** `pgm model` samples the project DTM on a
   regular 10 m grid over the model extent (`modelling.model.dtm_spacing_m`; origin on a multiple
   of the spacing) and reads it back by bilinear interpolation (`domain.topography.TopographyGrid`,
   numpy only). The grid, not the DTM function, goes to the modeller, as a raster would. GemPy
   (`WeatheringProfile`) splits air from rock on it and hangs the weathering bases from it. The
   collar elevations are reported against the DTM (collar RL minus DTM: mean, RMS, largest) in
   `model_report.md` and `model_validation.json`; they no longer shape the ground.
2. **Collar interpolation stays available** (`modelling.model.topography: collars`) for a project
   without a DTM and for comparison; the default is `dtm`.
3. **The block model reaches the DTM.** Its top is the higher of the highest collar and the
   highest DTM node, plus the margin, so no rock above the collars is cut off.

Alternatives considered: passing the DTM function itself to the modeller (no resampling) would be
exact on synthetic data but unlike any real workflow, which reads a raster; a finer grid (5 m)
changes the RMSE by centimetres at four times the memory. Fitting the spline to collars *and* DTM
nodes would mix a dense, accurate source with a sparse one for no gain.

## Consequences

On the default data (run of 2026-12-11) the topography RMSE against the true ground falls from
24.1 m to **0.60 m**, about what the 1.2 m DTM error allows. Collar RL minus DTM: mean +0.05 m,
RMS 0.78 m, largest 1.84 m over 120 collars. Lithology agreement moves by less than 0.1 point
(97.35 to 97.27 % against the logs, 98.41 to 98.33 % against the truth; held-out 96.54 to
96.51 %); weathering 97.23 to 97.24 % (98.08 to 98.13 % against the truth). The stock F1 stays
0.849. Because the DTM is no longer pinned to the collars, the top metre or two of a few holes can
now lie above the modelled ground: 12 volcaniclastic composites are predicted as air.

The ground also moves the shell: with the DTM, and before any constraint (ADR-0027), the
statement would be 60 Mt at 0.25 % Cu and 0.25 g/t Au (146 kt Cu, 471 koz Au) instead of 57 Mt
(140 kt Cu, 450 koz Au); the shell holds 340 Mt in the ground (strip ratio 4.6) instead of 330 Mt.

The DTM is synthetic and shares the generator's ground; a real DEM would carry its own vertical
datum, vegetation bias and resolution (DEMNAS: EGM2008, 0.27 arc-second), which this test cannot
show (TD-028).
