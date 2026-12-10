# ADR-0008: Variography from fans, standardised variograms and a downhole nugget

Status: Accepted (2026-12-10) · Spec 003 AC25-AC28 · Supersedes the variography part of the
Phase 3 implementation (gstools fit with a fixed N315 azimuth)

## Context

The first estimation release fitted variograms in three fixed directions (N315, N45, vertical)
with the azimuth taken from the geology, lags of 20 m horizontally and 8 m vertically, a total sill
up to 1.2 times the variance, ranges bounded at 500 m and the nugget free. The result had a zero
nugget in four of five domains although the field duplicates show a non-zero relative error,
ranges at the 500 m bound, and a vertical range in the thin weathering sheets that has no physical
meaning (the sheets are 12 to 35 m thick). The vertical POR_HYP Cu fit stopped at the bound. Top-
cuts were set at the 99.5th percentile without looking at the distribution, and short residual
composites carried the same weight as full ones.

## Decision

**Top-cut (AC25).** Per domain and element, a top-cut is applied only where the
log-probability plot shows an outlier population: a line is fitted to the main population
(cumulative probability 0.50 to 0.95, normal scores against log grade) and the cap is the last
value on that line before the tail departs from it by more than 0.5 log units. A Parrish decile
check (top decile above 40 % of the metal, or top percentile above 10 % and twice the next one)
can also call for a cap. Every choice is reported with its log-probability plot, cutting curve,
CV before and after, samples cut and metal removed (`eda_report.md`, `top_cut.csv`).

**Composites (AC26).** 4 m: two whole 2 m samples, at most half the 10 m bench, and the lag of
the downhole variogram. Composites shorter than half that length (slivers between two contacts)
are excluded from estimation; the other composites carry their length as a weight in every
statistic and in declustering.

**Experimental variograms (AC28).** Standardised variograms `1 - rho(h)` (correlograms, sill 1)
computed from all pairs within the largest lag (KD-tree), so every domain and direction is on the
same scale and the sill does not depend on the local mean. Lags reach half the extent of the
domain along each axis. The angle tolerance and largest lag come from a short schedule, narrowest
first ((22.5, 20 m), (22.5, 40 m), (30, 30 m), (45, 20 m)); the first set whose fit passes the
acceptance criteria is kept and recorded.

**Orientation (AC28).** Variogram fans, not the geology: the most continuous horizontal azimuth,
then the most continuous plunge in the vertical plane of that azimuth, then the most continuous
direction across the major axis (rotation). Continuity is the mean standardised variogram over
the lags up to 100 m with at least 30 pairs. Gold is fitted in the copper orientation of its
domain unless that orientation fails the acceptance criteria for gold; gold then gets its own fans.
A fan orientation is kept only when a model fitted in it passes the acceptance criteria. When none
does (sparse data, where a fan measures noise), the geological orientation, the configured azimuth
(N315, the stock elongation) with no plunge, steers the model and the search, and the model
records the fallback.

**Nugget (AC27).** Fixed before the fit from the downhole correlogram (pairs in the same hole, one
composite apart): the pair-weighted linear intercept of the first three lags, clipped to
`[0, gamma(first lag)]`. It is never below the measurement-error variance of a composite derived
from the field duplicates of that domain (half the mean squared relative difference, times the
mean squared grade, divided by the two samples per composite).

**Thin sheets (AC28).** A domain whose median intersected thickness along the holes is below
60 m is a sheet (supergene, oxide, leached). Its composites, and later its blocks, are unfolded
against the base of the sheet: `z' = z - base(x, y)`, the base interpolated from the bottom of the
deepest composite in each hole (inverse distance squared, eight holes). In that frame the sheet is
flat, the variogram is fitted in plan only and is zonal across the sheet: no range is fitted in a
direction the sheet is too thin to support.

**Model and acceptance (AC28).** Nugget plus one or two spherical structures, or a geometric
structure nested with one that is zonal along one axis, fitted by weighted least squares (weights
pairs / model^2) on the lags before the first value above 1.2 (the stationary window). The
simplest model that passes is kept; otherwise the one with the smallest worst misfit is kept and
flagged FAIL. Acceptance, printed on every figure and stored in the JSON:

- total sill (nugget plus structures) between 0.8 and 1.2 of the variance;
- pair-weighted mean absolute misfit at most 0.10 in every direction, downhole included;
- no fitted range within 2 % of its bound (the domain extent, 600 m, or the 90th-percentile
  thickness of a sheet).

## Consequences

On the default data no domain shows an outlier population, so no top-cut is applied (the top
percentile holds 2.4 to 7.3 % of the metal; the previous 99.5th-percentile caps removed metal
without evidence). All ten fits pass. The nugget is 0.017 to 0.089 of the variance in every
domain, never zero. The POR_HYP Cu major axis plunges 45 degrees towards N315 (rotation 90
degrees), with ranges 232 / 180 / 96 m, inside every bound; the halo is steep (N330, plunge 75).
The weathering sheets are continuous in plan (N150 to N105, 260 to 520 m) and zonal across the
sheet.

The thin-sheet decision leans on the drilling being sub-vertical: the along-hole thickness is
then close to the true thickness. A sheet folded over itself would need a proper unfolding
surface, not a base interpolated from the holes. The tolerance schedule is a search over
experimental parameters; it is bounded, recorded and judged by the same criteria, but a
practitioner reviewing the figures still has the last word. It also has a cost: a fit that
fails is refitted with every set of the schedule (and gold that fails in the copper orientation
once more in its own, and in the geological orientation if neither passes), so sparse data
that rarely pass take longer than data that do. The `ci-small` smoke configuration, 15 holes,
therefore uses the first set only; there most fits fail and fall back to the geological
orientation, which keeps kriging below the nearest-neighbour error against the truth (with the
fan orientations it was above). gstools is no
longer used for variography; it still generates the synthetic field.
