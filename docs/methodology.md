# Methodology

Audience: a geologist or resource-estimation practitioner who wants to know what was done to the
data, why, and how far the numbers can be trusted. Everything here is **synthetic and fictional**
(the Bukit Hijau porphyry Cu-Au deposit; the location is not real). The workflow is real; the
numbers are illustrative only and are **not** a JORC Code (2012) or KCMI Code (2017) estimate: no
Competent Person has reviewed them.

Reproduce everything with `pgm all --config configs/default.yaml` (the estimation step alone takes
about 2.5 minutes). `configs/ci-small.yaml` runs the same chain on a small deposit
in under two minutes. Numbers below come from the default configuration, seed 20261210.

## 1. Data

A seeded generator (`pgm synth`) builds a true geological model and a true 3D grade field (10 m
grid, `data/raw/truth/`), then drills it. The design decisions are in ADR-0014.

**Geology.**

- 120 holes (27 with an RC pre-collar of 36-72 m and a diamond tail) on a jittered pad grid of
  about 90 m inside a NW-elongated ellipse (azimuth N315), 250-600 m deep, one downhole survey
  station every 30 m, 2 m sample intervals;
- a blind diorite-porphyry stock (steep, narrowing upward, elongated NW) in andesite and
  volcaniclastic host, with a **second, late and lower-grade intrusive phase** (`PO2`, Cu x0.30,
  Au x0.40: it dilutes grade), a **hydrothermal breccia body** (`BRX`, inside the stock, Cu x1.45,
  Au x1.30), a barren dyke and **one normal fault** (70 degrees dip, 35 m throw) that offsets the
  host contact and the dyke, not the stock;
- hypogene Cu-Au mineralisation **bound to the porphyry**: grade steps down across the contact (to
  0.50 of the inside Cu and 0.62 of the inside Au, over a 6 m ramp) and decays through a gradational
  halo of 70 m in the host. The step is configuration (`contact_step_cu`, `contact_step_au`,
  `halo_length_m`), so contact analysis has something to detect and a hard contact can be generated
  by setting the step to zero;
- weathering follows a **flatter paleo-water-table** surface, not the topography; the supergene
  blanket is thin (at most 24 m) and patchy (present over about 55 % of the mineralised area), the
  oxide and leached zones are thin, and the topography has 204 m of relief across the collars (more
  on the truth grid);
- **Cu is decoupled from Au in the leached and oxide zones** (copper leached to 0.25 and 0.70 of
  its hypogene value with extra independent scatter, gold residual at 1.15): the correlation of log
  Cu and log Au in the true field is 0.91 in the hypogene zone, 0.56 in the supergene zone, 0.21 in
  oxide and 0.07 in the leached cap (targets are configuration; they are verified in the tests).

**What the database holds** (row counts of the committed default dataset):

| Table | Rows | Notes |
|---|---:|---|
| collar, survey | 122, 1,974 | 120 holes plus 2 duplicate-collar defects; planned orientation on every collar |
| assay | 28,952 | Cu (%), Au (ppm); laboratory method, certificate number, received and reported dates; 47 intervals are `NS` (not sampled: core loss in the leached cap) |
| lithology, alteration | 1,778, 1,215 | logged with errors near contacts (see below); alteration zoned potassic -> phyllic -> argillic with a propylitic halo |
| recovery | 18,854 | core recovery and RQD per 3 m run (mean recovery 94.8 %, mean RQD 79.8 %; low in the leached cap) |
| density | 5,686 | Archimedes; 289 wax-coated (porous rock below 2.45 t/m3) |
| seqcu | 132 | CuT, CuAS, CuCN, oxide and supergene samples only |
| multielement | 28,905 | Mo (ppm) and S (%) |
| qc, crm | 5,061, 3 | CRMs, blanks and three duplicate types (field, coarse, pulp), numbered inside the routine ticket sequence |

**Logging is imperfect.** The logs are generated from the truth with a configurable
misclassification rate in the 3 m next to a contact (defaults: 20 % lithology, 35 % weathering,
45 % alteration). The true logs are kept in `truth/true_log.csv` so the model can be judged against
the truth and not only against the logs (Section 5).

**Defects.** 10 deliberately injected defect types (overlaps, gaps, reversed intervals, duplicate
collars, below-detection strings, sentinel values, a collar elevation outlier, missing surveys, ...),
a biased CRM batch (the whole batch is biased: routine samples as well as the CRMs), four
contaminated blanks and two CRM inserts with the wrong label.

The true field is used only to **measure** results (model accuracy, estimation error). It is never
an input to modelling or estimation.

## 2. Validation, QA/QC and curation

**Validation** (`pgm validate`) runs one rule per defect type and reports 46 issues (27 errors,
19 warnings) in 122 collars, 28,952 assays: for example 6 overlapping intervals, 4 reversed
intervals, 3 intervals beyond the hole depth, 2 duplicate collars, 4 duplicate sample IDs, 6 sentinel
values (-999 style), 12 below-detection strings, 2 holes with no survey. The collar elevation is
checked against the **DTM** (threshold 10 m), not against neighbouring collars: with hundreds of
metres of relief, neighbours are no reference.

**QA/QC acts** (`pgm qaqc`, ADR-0016): the review does not only draw charts.

- CRMs are control-charted against the certified value (warning beyond 2 SD, fail beyond 3 SD, or
  the second of two consecutive warnings on the same side); a **moving-average bias chart** per CRM
  (window 5) shows drift. One batch, B0662, fails (Cu +11.5 %, Au +8.0 % against the certified
  values).
- A **failed batch flags its routine samples**, not only its CRMs: `reassay_requests.csv` lists
  them (52 requests in all, including the neighbours of the contaminated blanks) and
  `batch_impact.csv` states what the failure is worth if the assays are used as reported (B0662:
  40 samples, 80 m in one hole, 0.14 % of the metres, 0.23 % m of copper overstated).
- A **contaminated blank** (above 5x the detection limit; four found) triggers a check of the two
  routine samples either side (`blank_adjacent`).
- Duplicates are assessed by type, each with its own HARD limit (half absolute relative difference,
  90th percentile): field 20 %, coarse reject 10 %, pulp 5 %. Results (Cu, Au): field 13.0 % and
  13.7 %, coarse 6.4 % and 6.4 %, pulp 3.4 % and 3.5 %; all inside their limits.
- A CRM insert whose value matches another CRM's certificate rather than its own label is reported
  as a **mislabel** (two found: S010675 and S018865) and is excluded from its CRM's control chart.
- Control samples never enter the estimation data.

**Failed-batch policy** (ADR-0016): the default is `quarantine`: the Cu and Au of a failed batch are
held out of the modelling extract until the re-assay returns (the sample and interval remain,
flagged `quarantined`); `include_flagged` keeps the values with a `failed_batch` flag and is a
documented risk decision, not a default.

**Curation** (`pgm curate`, ADR-0015) is a **query register**, not a repair step. It never changes
the length of a sampled interval and never interpolates a value. Each issue becomes a query with an
owner and a status in `outputs/curation/queries.csv` (59 queries, of which 47 open and 12 closed,
by rule: 12 `bdl_to_half_dl`, 12 `gap_retained`, 6 `sentinel_to_missing`, 6
`quarantine_overlapping_interval`, 4 `swap_reversed_interval`, 4 `rename_duplicate_sample_id`,
4 `flag_blank_adjacent`, 3 `quarantine_interval_beyond_depth`, 2 `drop_duplicate_collar`,
2 `crm_mislabel`, 2 `planned_orientation_low_confidence`, 1 `quarantine_failed_batch`,
1 `provisional_collar_elevation_from_dtm`). Overlapping and out-of-range intervals are held out of
the extract and asked of the logging geologist, not trimmed; the elevation outlier takes a
provisional DTM elevation until the surveyor answers. Gaps are kept as gaps (12, not invented).
Two holes without a survey (BH070, BH111) stay in the database with their planned orientation and
`survey_confidence = LOW`: classification caps blocks within 70 m of them at INFERRED
(Section 9). The modelling dataset is a **frozen, dated and versioned extract**
(`BH-extract-<date>-v1`, `extract_manifest.json` with a SHA-256 per table): 120 holes, zero errors
on re-validation.

## 3. Desurvey

Hole paths use **minimum curvature**: between two survey stations the hole follows the circular arc
that honours both orientations; positions at any depth along it are exact for circular holes.

Evidence for the implementation (spec AC5): the unit tests check (a) vertical and straight inclined
holes, (b) an analytic circular arc (a hole building from vertical on a known radius) to within
1 cm, (c) agreement with a numerical integration of the interpolated tangent, and (d) agreement with
an independent implementation of the standard textbook station-to-station equations. **A published
numeric worked example was not found and verified**, so AC5 as worded in the spec ("matches a
published reference example within 0.01 m") is met through the analytic and textbook-equation
checks, not through a published numeric example. This is recorded as a deviation.

## 4. Compositing and capping

Samples are split at lithology and weathering contacts so that no composite crosses a domain
boundary, then composited to **4 m** length-weighted (the metal grade x length is conserved). A
residual shorter than half the composite length is merged to its neighbour; a composite with less than half its
length covered by assays has no grade. Below-detection values enter at half the detection limit.

**Composite length (AC26).** 4 m is two whole 2 m samples (no sample is split), at most half the
10 m bench and block height (every bench holds two or more composites, so the vertical
discretisation of a block is informed), and the lag of the downhole variogram that fixes the nugget
(Section 7). The lengths run from 2.0 to 5.5 m (median 4.0 m); 331 of the 13,864 composites used
are shorter than 4 m (the last composite before a contact or the end of a hole). A composite
shorter than 2 m (a sliver between two contacts; one, in the stock) is excluded from estimation;
the others carry their length as a weight in every statistic and in declustering
(`outputs/estimation/eda_report.md`, `composite_lengths.png`).

**Top-cut (AC25).** The top-cut is chosen per estimation domain and element from the evidence, not
at a fixed percentile: the log-probability plot (a line fitted to the P50-P95 main population; a cap
only where the upper tail rises more than 0.5 log units above it), the decile analysis (a cap if the
top percentile holds more than 10 % of the metal, or the top decile more than 40 % with a top
percentile above twice the 98-99th percentile) and the cutting curve, metal removed against the cap
(`outputs/estimation/top_cut/top_cut_<domain>.png`, `top_cut.csv`).

| Domain | CV Cu / Au | Top decile metal Cu / Au | Top percentile metal Cu / Au | Tail departure | Cap | Samples cut | Metal removed |
|---|---|---|---|:--:|---|---:|---:|
| POR_HYP | 0.44 / 0.44 | 18.9 / 18.4 % | 2.4 / 2.5 % | no | none | 0 | 0 % |
| HALO_HYP | 1.21 / 1.12 | 39.7 / 37.5 % | 7.2 / 7.2 % | no | none | 0 | 0 % |
| SUPERGENE | 1.38 / 1.28 | 45.1 / 43.0 % | 6.5 / 6.2 % | no | none | 0 | 0 % |
| OXIDE | 1.29 / 1.30 | 42.9 / 43.8 % | 6.9 / 7.3 % | no | none | 0 | 0 % |
| LEACHED | 0.99 / 0.99 | 32.5 / 32.1 % | 4.5 / 4.2 % | no | none | 0 | 0 % |

No domain has an outlier population: the upper tails stay on the main lognormal line, and the top
percentile holds 2.4-7.3 % of the metal. The supergene and oxide sheets have a top decile above
40 % of the metal, which reflects their skewed distributions; their log-probability plots show no
detached tail and their top percentile stays below 10 % of the metal. So no top-cut is applied. The
fixed 99.5th-percentile caps used before removed metal without such evidence.

## 5. Geological model

`pgm curate`, `pgm model`, `pgm blockmodel` build the model from the curated logs with GemPy
(implicit modelling: topography, stock contact, dyke, weathering surfaces) and then a 10 x 10 x 10 m
block model carrying lithology, weathering and domain codes (ADR-0014).

**What is modelled and what is not.** The model has one stock, one host contact and one dyke. The
late phase `PO2` and the breccia `BRX` are logged, exported and carried to the drillhole tables and
the domains, but **are modelled as part of the stock** (`POR`): the block model does not show the
dilution of `PO2` or the enrichment of `BRX`. The fault is **not a GemPy fault object**: the host
and dyke contact picks are moved back across the fault plane (unfaulted), the surfaces are
interpolated, and the result is moved forward again (refaulted); the stock is not displaced by the
fault. An interpreted fault is therefore an input (`modelling.model.fault`), not something the
model finds.

**Contact picks ignore log slivers.** Logging errors flip pieces of core next to a contact, and
each flip would be picked as two contacts. Logged runs thinner than 4 m
(`modelling.model.pick_min_run_m`) are absorbed into their longer neighbour before the contacts are
picked. Without this the default dataset gave 125 stock picks instead of 45 and a stock four times
too large (precision 0.30 against the true stock).

**Agreement is stated twice.** The logs now carry errors near contacts, so agreement with the logs
is not agreement with the geology. The AC7 gate (agreement at the composites >= 90 %, `pgm model`
exits 1 below it) is evaluated against the logs, which is all a modeller can measure; the report
repeats every check against the true geology, which only a synthetic deposit can offer.

| Check (default configuration) | Against the logs | Against the true geology |
|---|---:|---:|
| Lithology, all 120 holes (15,451 composites) | 97.40 % | 98.46 % |
| Lithology, 24 held-out holes (every fifth hole removed and refitted) | 96.51 % | 97.53 % |
| Weathering zone, all holes | 97.23 % | 98.08 % |

The composites whose logged code differs from the true one are 1.28 % for lithology and 2.78 % for
weathering. The weaker weathering zones are the thin, patchy ones (against the truth: oxide 80.4 %,
supergene 72.5 %, leached 97.8 %, hypogene 99.4 %). On points sampled within 100 m of the picks the
lithology accuracy against the true geometry is 97.9 %; the stock (porphyry, with its phases and
breccia) has precision 0.75 and recall 0.98, so the modelled stock is still generous, as in
Section 8. The topography RMSE is 24.1 m (it was 5.3 m on the old, gentle ground): 120 collars
constrain a ridge-and-valley surface with about 200 m of relief only loosely. The ci-small
configuration (16 holes) passes the gate too (97.4 % against the logs, 99.0 % against the truth).

## 6. Estimation domains and exploratory analysis

Estimation domains come from the lithology and weathering codes (`outputs/estimation/eda_report.md`):

| Domain | Meaning | Composites | Holes | Cu mean / declustered (%) | Cu CV | Cu-Au r |
|---|---|---:|---:|---|---:|---:|
| POR_HYP | porphyry stock (with its phases and breccia), hypogene | 2,056 | 40 | 0.327 / 0.307 | 0.54 | 0.79 |
| HALO_HYP | host-rock halo, hypogene | 11,382 | 118 | 0.035 / 0.027 | 1.10 | 0.90 |
| SUPERGENE | supergene blanket (thin, patchy) | 232 | 56 | 0.049 / 0.039 | 1.26 | 0.62 |
| OXIDE | oxide zone | 625 | 109 | 0.022 / 0.020 | 1.20 | 0.53 |
| LEACHED | leached cap | 518 | 91 | 0.008 / 0.008 | 1.28 | 0.26 |
| WASTE | barren dyke | 596 | n/a | not estimated | | |

The weathering domains (leached, oxide, supergene) are taken as such wherever they occur, whatever
the underlying lithology; the hypogene zone is split by lithology into the stock and the halo.
A weathering zone overprints the host, so a leached, oxide or supergene block belongs to that domain whatever its
lithology, and the dyke wins over everything. The three main domains (POR_HYP, HALO_HYP, SUPERGENE) carry
the acceptance gate; the thin oxide and leached sheets are reported but not gated.
**Contact analysis and boundaries (AC30, ADR-0009).** The grade of the stock and halo composites is
profiled against the signed along-hole distance to the stock contact, in the holes that cross it
(8 m bins up to 80 m on each side; `outputs/estimation/contact_profile.png`, `contact_report.md`).
The rule: a hard boundary where the step in grade at the contact is at least half the contrast
between the far-field means of the two domains; otherwise a soft boundary, with the sharing
distance set by how far the gradational zone reaches. The step at the stock contact is -0.033 %
Cu, 9 % of the far-field contrast of -0.353 % Cu: the grade is gradational, so the **POR/HALO
boundary is soft**, and composites within 36 m of the contact are shared by both domains. The
effect on the stock bias (Section 8): the OK mean of the stock falls from 0.361 % Cu (hard) to
0.354 % (soft) against a true 0.31 %, and the block-support bias from +0.052 to +0.042 % Cu. The
weathering boundaries stay **hard** (a block is estimated only from composites of its own weathering
domain), and the dyke is a hard boundary treated as waste (it is neither estimated nor does it feed
any neighbour).

**Declustering.** The pad drilling is denser in the core than in the halo, so the raw composite mean
overstates the mean grade (for example HALO_HYP Cu 0.035 % raw against 0.027 % declustered).
Cell declustering is implemented in-house: each composite gets a weight inversely proportional to
the number of composites in its cell; to remove the dependence on the grid origin the weights are
averaged over 16 shifted grids; the cell size is chosen from 20-200 m by the minimum declustered
mean rule. The chosen cell is **200 m, the upper limit of the candidate range, in eight of the ten
domain and element pairs** (only the supergene blanket has an interior minimum, at 150 m; the
leached-cap Cu minimum sits at the smallest cell, 20 m): the declustered mean mostly decreases
monotonically with the cell size. This is a known weakness of the minimum-mean rule when the
data are clustered along one direction and the domains are thin shells. The cell-declustered values
are therefore a secondary diagnostic, not the acceptance reference (ADR-0007, Section 8).

**Cu-Au correlation** now falls from the stock to the weathering zones: 0.79 in the stock, 0.90 in
the hypogene halo, 0.62 in the supergene blanket, 0.53 in the oxide zone and 0.26 in the leached
cap. This is what the generator builds in (copper is leached while gold stays, ADR-0014); the old
generator gave 0.93-0.96 in every weathering zone, which no real oxide zone shows. Cu and Au are
estimated separately, each with its own variogram, so the lower correlation costs nothing here, but
a co-estimation or a Cu-for-Au proxy would now be wrong in the leached and oxide zones.

## 7. Variography and kriging

All numbers: `outputs/estimation/variograms/` (one JSON, one PNG per domain and element, and
`variogram_models.csv`) and `kna_report.md`. The decisions are recorded in ADR-0008 (variography) and
ADR-0009 (parent block, neighbourhood, contact).

**Experimental variograms (AC28)** are computed in-house per domain and element (domains with at
least 150 composites) as standardised variograms, `1 - rho(h)`: the correlogram removes the head
and tail mean and variance of each lag, so the sill is 1 by construction, domains and directions
compare on one scale, and a trend or proportional effect weighs less than in the raw
semivariogram. The model is rescaled by the domain variance for kriging, which runs in original
units (Cu %, Au g/t). Lags reach half the domain extent along each axis (the lag spacing is one
eighth of that reach, between 8 m and 20 m). A lag with fewer than 30 pairs, or beyond the first lag
that rises above 1.2 (a trend, not spatial correlation), stays on the figure but is not fitted.

**Nugget (AC27).** The nugget is fixed first, from the **downhole** variogram: pairs along the same
hole at the composite length (4 m), the first three lags extrapolated to zero distance. It is never
set below the measurement error that the field duplicates imply (relative error variance of the Cu
pairs 0.0063 from 1,448 pairs, divided by the two samples a composite averages). No domain has a
zero nugget; the fit of the directional variograms does not move it.

**Orientation (AC28).** Variogram fans, not a fixed azimuth: a horizontal fan every 15 degrees gives
the azimuth of greatest continuity (mean of the standardised variogram over the lags up to 100 m),
a fan in the vertical plane of that azimuth gives the plunge, and a fan across the major axis gives
the rotation of the semi-major axis. Gold uses the copper orientation of its domain, unless the
gold variogram fails the acceptance criteria there and passes in its own orientation. A fan
orientation is kept only when a model fitted in it passes the acceptance criteria; otherwise the
geological orientation (N315, flat) is used. On the default data every fit passes in its fan
orientation.

**Thin sheets (AC28).** The supergene, oxide and leached domains are sheets (median intersected
thickness below 60 m): a vertical range in elevation would only measure the sheet thickness. Their
coordinates are unfolded, `z' = z - base(x, y)`, with the base of the sheet interpolated in plan
(inverse distance squared over the 8 nearest holes) from the bottom of the deepest composite of
each hole, so the vertical axis measures the position in the sheet; the
orientation is flat (a horizontal fan only), and the across-sheet range is bounded by the
90th-percentile thickness. Where the across-sheet variogram does not reach the sill within the
sheet, the structure is zonal (range shown as `inf`): the grade is continuous across the sheet and
the model claims no physical range there.

**Model and acceptance.** Nugget plus one or two nested spherical structures, with zonal candidates
along the major, semi-major or minor axis, fitted by weighted least squares (weights pairs /
model^2, Cressie 1985) over the three principal directions; the simplest model that meets the
acceptance criteria is kept. A fit is accepted when the total sill is in 0.8-1.2, the pair-weighted
mean |model - experimental| is at most 0.10 in every direction, and no range lies within 2 % of its
bound. If no model passes, the experimental variograms are recomputed with the next (angle
tolerance, largest lag spacing) pair of a fixed schedule, (22.5 degrees, 20 m), (22.5, 40), (30, 30),
(45, 20), and the first passing fit is kept. Every figure shows the used and the skipped lags,
the model, the nugget, the misfit per direction, the fans, and the acceptance result in its
title.

| Domain | Element | Orientation (az / plunge / rot) | Nugget (std.) | Nugget from | Structures (std. sill, ranges major / semi / minor m) | Worst misfit | Acceptance |
|---|---|---|---:|---|---|---:|:--:|
| POR_HYP | Cu | 315 / 45 / 90 | 0.088 | downhole | 1.05 (232 / 180 / 96) | 0.096 | pass |
| POR_HYP | Au | 315 / 45 / 90 | 0.089 | downhole | 0.67 (166 / 182 / 48) + 0.44 (167 / 183 / inf) | 0.057 | pass |
| HALO_HYP | Cu | 330 / 75 / 90 | 0.026 | downhole | 0.97 (514 / 338 / 175) | 0.069 | pass |
| HALO_HYP | Au | 330 / 75 / 90 | 0.030 | duplicates | 0.96 (431 / 327 / 151) | 0.077 | pass |
| SUPERGENE | Cu | 150 (unfolded) | 0.028 | downhole | 1.17 (494 / 256 / inf) | 0.095 | pass |
| SUPERGENE | Au | 150 (unfolded) | 0.025 | downhole | 1.18 (441 / 249 / inf) | 0.075 | pass |
| OXIDE | Cu | 150 (unfolded) | 0.026 | downhole | 1.17 (520 / 291 / inf) | 0.083 | pass |
| OXIDE | Au | 150 (unfolded) | 0.031 | duplicates | 1.17 (489 / 230 / inf) | 0.100 | pass |
| LEACHED | Cu | 120 (unfolded) | 0.044 | downhole | 0.50 (367 / inf / inf) + 0.67 (367 / 66 / inf) | 0.097 | pass |
| LEACHED | Au | 105 (unfolded) | 0.017 | downhole | 1.13 (259 / 327 / inf) | 0.084 | pass |

All ten fits pass. The stock has the clearest structure: the Cu major axis plunges 45 degrees
towards N315, along the stock elongation, with ranges of 232 / 180 / 96 m, all inside their bounds;
the fixed vertical axis used before put the vertical range at its 500 m bound. The halo is steep
(N330, plunge 75) and long (514 m): part of that continuity is the trend of grade decaying away
from the stock (Section 10). The nugget is 2-9 % of the variance: highest in the stock (0.09), lowest
in the leached sheet.

**Kriging neighbourhood analysis (AC29).** The parent block, the neighbourhood and the
discretisation are chosen by ordinary kriging of test positions in the stock and the halo (Cu,
500 positions per domain) and four sweeps, each fixing the winner of the previous one: parent size,
largest neighbourhood, smallest neighbourhood, discretisation. Metrics: slope of regression,
kriging efficiency (BV - KV) / BV, the weight simple kriging gives to the mean, and the sum of the
negative weights.

| Parent (m) | Slope | Kriging efficiency | SK weight of the mean |
|---|---:|---:|---:|
| 10 x 10 x 10 | 0.964 | 0.825 | 0.021 |
| 20 x 20 x 10 | 0.964 | 0.842 | 0.025 |
| **30 x 30 x 10** | **0.959** | **0.847** | **0.034** |
| 40 x 40 x 10 | 0.951 | 0.849 | 0.047 |
| 50 x 50 x 10 | 0.939 | 0.840 | 0.064 |
| 60 x 60 x 10 | 0.924 | 0.828 | 0.084 |

The rule takes the smallest parent whose efficiency is within 0.005 of the best: **30 x 30 x 10 m**,
one third of the about 90 m drill spacing (the 10 m blocks used before had an efficiency of 0.825).
At most **16** composites (slope 0.958 against 0.959 with 24 or 32; 0.916 with 8); at least **8**
(estimates 630 of the 663 test blocks that the most permissive minimum estimates, above the 95 %
floor; 10 would drop to 541). Discretisation **4 x 4 x 2**: the block variance is within 1 % of the
finest candidate (2 x 2 x 1 is 4.2 % off).

**Local ordinary kriging** (`LocalOrdinaryKriging`, own implementation behind the `GradeEstimator`
port):

- Support: each 30 x 30 x 10 m parent cell is estimated once per domain it contains, as the
  average of its 4 x 4 x 2 discretisation points. The 10 m sub-blocks keep the volume: a sub-block
  inherits the estimate of its parent cell **in its own domain**, so a parent cell that straddles a
  contact carries two estimates, each over the right volume (AC29).
- Search: an ellipsoid oriented like the variogram (azimuth, plunge, rotation), radii equal to the
  fitted ranges clipped to 100-300 m; blocks with no composite within 150 m are not estimated;
  8-16 composites, at most 4 per drillhole. Thin sheets are searched in the unfolded frame.
- 573,034 sub-blocks are estimated; the whole estimate step (variography, neighbourhood
  analysis, kriging and validation) takes about 2.5 minutes.
- Outputs per block: Cu_ok, Au_ok, kriging variance, slope of regression (Vann et al., 2003), number
  of samples and holes, mean distance to the nearest composite. The nugget is on the diagonal only;
  the covariance to the block excludes it. Negative estimates would be set to zero and counted:
  none occurred.
- NN and IDW estimators are run with the same search for validation only. The OK implementation is
  tested against hand-solved systems (two and three samples), exactness at a data point, symmetry,
  weight sum of one and a variance of zero for a point on a datum.

## 8. Validation of the estimate

All numbers: `outputs/estimation/validation_report.md` and `validation.json`.

**Global mean (AC9, first criterion, ADR-0007).** The gate compares the kriged (OK) mean of the
estimated blocks with the **nearest-neighbour (polygonal) declustered mean** of the same blocks, within
5 % per main domain (POR_HYP, HALO_HYP, SUPERGENE) and element: the standard global-bias check of
resource estimation. The thin oxide and leached sheets are reported, not gated. The true mean (read from
the synthetic field, only to judge) is shown next to both.

| Domain | Element | OK | NN | OK vs NN | Gate | True | OK vs NN (informed blocks) |
|---|---|---:|---:|---:|:--:|---:|---:|
| POR_HYP | Cu % | 0.354 | 0.356 | -0.6 % | pass | 0.312 | -0.5 % |
| POR_HYP | Au g/t | 0.307 | 0.313 | -1.9 % | pass | 0.267 | -1.6 % |
| HALO_HYP | Cu % | 0.041 | 0.040 | +2.0 % | pass | 0.039 | +1.5 % |
| HALO_HYP | Au g/t | 0.046 | 0.045 | +1.3 % | pass | 0.043 | +1.1 % |
| SUPERGENE | Cu % | 0.140 | 0.138 | +0.9 % | pass | 0.135 | +0.7 % |
| SUPERGENE | Au g/t | 0.075 | 0.074 | +0.6 % | pass | 0.073 | +0.3 % |
| OXIDE | Cu % | 0.040 | 0.040 | +0.4 % | not gated | 0.038 | +0.4 % |
| OXIDE | Au g/t | 0.069 | 0.068 | +0.4 % | not gated | 0.067 | -0.1 % |
| LEACHED | Cu % | 0.013 | 0.013 | -1.1 % | not gated | 0.012 | -1.2 % |
| LEACHED | Au g/t | 0.103 | 0.106 | -2.9 % | not gated | 0.108 | -3.1 % |

**Status: met.** OK is within 2.0 % of the NN mean in every main domain and element, and within
2.9 % in the thin sheets. The **secondary diagnostic** is the cell-declustered composite mean (cell
size 200 m, no interior minimum in nine of ten cases, see Section 6): against it the informed OK
blocks differ by -1.3 % (stock Cu) to +31 % (leached Cu); the gap measures the weakness of cell
declustering on thin trend-dominated shells, not a bias of the estimator, because OK and NN (two
independent estimators) agree and both sit close to the true mean outside the stock. In the stock
both OK and NN are above the true mean (0.354 and 0.356 against 0.312 % Cu): see the stock bias
below.

**Swath plots (AC31)** in X, Y and Z (40 m slices) are in `outputs/estimation/swaths/`, one per
main domain and element plus all-domain Cu and Au. They show **informed blocks only** (Inferred or
better), the OK and NN (declustered) means and the composite mean of each slice, with the number of
composites per slice as bars, so a slice that departs on two composites reads as such. A visual
check section and plan (composites over blocks) are `visual_check_section.png` and
`visual_check_plan.png`.

**Error against the true field at block support (AC31).** The generator's 10 m true grade is averaged
over the sub-blocks of each parent cell and domain, the volume that carries one estimate, and each
estimate is compared with that average: like-for-like support, so the RMSE no longer contains the
change of support from point to block (validation only; the truth is never used to estimate).

| Domain | Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |
|---|---|---:|---:|---:|---:|---:|---:|
| ALL | Cu (%) | 0.0348 | 0.0471 | 0.0364 | +0.0053 | +0.0048 | 0.95 |
| ALL | Au (g/t) | 0.0367 | 0.0500 | 0.0373 | +0.0060 | +0.0058 | 0.92 |
| POR_HYP | Cu (%) | 0.1076 | 0.1364 | 0.1113 | +0.0421 | +0.0434 | 0.84 |
| HALO_HYP | Cu (%) | 0.0200 | 0.0291 | 0.0213 | +0.0028 | +0.0021 | 0.95 |
| SUPERGENE | Cu (%) | 0.0593 | 0.0908 | 0.0626 | +0.0052 | +0.0039 | 0.97 |

OK beats NN in every domain and element (26 % lower RMSE for Cu over all domains): the second AC9
criterion is met. The figures are not comparable with the earlier point-support RMSE (0.0445 % Cu
for 10 m blocks against point truth): the support changed as well as the estimate.

**Leave-one-hole-out cross-validation (AC31).** Each hole is removed in turn and its composites are
re-estimated by OK at point support from the other holes of the domain, with the same model and
search. The slope is the regression of the composite grade on its estimate (1 = no conditional bias).

| Domain | Element | Composites | Mean error | RMSE | r | Slope |
|---|---|---:|---:|---:|---:|---:|
| POR_HYP | Cu (%) | 1,974 | -0.0040 | 0.1040 | 0.83 | 1.06 |
| POR_HYP | Au (g/t) | 1,974 | +0.0001 | 0.1096 | 0.76 | 0.97 |
| HALO_HYP | Cu (%) | 9,827 | +0.0026 | 0.0370 | 0.93 | 1.02 |
| HALO_HYP | Au (g/t) | 9,819 | +0.0028 | 0.0341 | 0.92 | 1.00 |
| SUPERGENE | Cu (%) | 827 | -0.0057 | 0.0998 | 0.94 | 1.06 |
| SUPERGENE | Au (g/t) | 827 | -0.0015 | 0.0551 | 0.92 | 1.03 |
| OXIDE | Cu (%) | 649 | -0.0013 | 0.0226 | 0.96 | 1.07 |
| OXIDE | Au (g/t) | 649 | -0.0016 | 0.0414 | 0.94 | 1.09 |
| LEACHED | Cu (%) | 388 | -0.0002 | 0.0062 | 0.91 | 1.01 |
| LEACHED | Au (g/t) | 388 | +0.0002 | 0.0533 | 0.92 | 1.02 |

The mean errors are small and the slopes are close to 1 (0.97-1.09): the data do not show a
conditional bias that the neighbourhood would have to correct.

**Stock bias.** In the stock the OK mean is 0.354 % Cu against a true 0.312 % (block-support bias
+0.042 % Cu; NN +0.043). The cause is the geological model, not the kriging: the modelled stock is
too generous (precision 0.77), and blocks are assigned to the stock, the richest domain, where the
truth is host rock with a lower grade. The soft POR/HALO boundary (Section 6) lowered the bias from
+0.052 to +0.042 % Cu (OK RMSE 0.114 to 0.108); what remains comes from stock volume far from any
contact, which estimation cannot repair.

## 9. Classification and resource report (AC10)

Classification is illustrative and based on three quantities per block: the number of holes found
in the search, the mean distance from the block to the nearest sample of each of its three nearest
holes, and the slope of regression of Cu.

| Class | Rule |
|---|---|
| Indicated | at least 3 holes with mean nearest-sample distance <= 70 m, and slope of regression >= 0.5 |
| Inferred | at least 2 holes within 140 m |
| Unclassified | everything else; not reported |
| Measured | not assigned: about 90 m pads do not justify it |

The block-by-block classes are then **smoothed into contiguous volumes** (AC33): a majority filter,
bench by bench, over a 7 x 7 block window (three sub-blocks on each side, the width of a parent
cell), two passes; a tie keeps the block's own class and unestimated blocks do not vote. Isolated
blocks of another class inside a volume disappear.

A block within 70 m (`low_confidence_radius_m`) of a hole whose orientation is only the planned one
(`survey_confidence = LOW`, Section 2) is capped at Inferred, whatever the rules above give: the
position of such a hole is not measured.

Tonnage uses block volume x assumed in-situ density (leached 2.3, oxide 2.4, supergene 2.5 t/m3;
hypogene by lithology: andesite 2.7, volcaniclastics 2.6, porphyry 2.65 t/m3). The densities are
assumptions, not measurements.

**Reasonable prospects (RPEEE, AC32, ADR-0010).** The statement is limited to an illustrative
ultimate pit shell: the Lerchs-Grossmann-equivalent maximum closure of the block values, solved as a
minimum cut with `scipy.sparse.csgraph.maximum_flow` on 30 x 30 x 10 m cells with 45 degree
precedence. Block value: the NSR of ore minus mining cost, or minus mining cost for waste.

**Illustrative economics (assumed round numbers, not a study):** Cu US$9,000/t, Au US$2,300/oz,
payable 90 % after treatment, refining and freight; mining US$2/t, processing US$8/t, G&A US$1/t;
overall slope 45 degrees. Flotation recoveries by **metallurgical domain** (AC33): hypogene Cu 88 %,
Au 70 %; supergene Cu 80 %, Au 60 %; oxide and leached 0 % (flotation does not recover oxide copper;
a heap-leach route would need its own test work, so they carry no NSR and are not reported). The
cut-off is on **NSR**, US$9/t (processing + G&A, a marginal cut-off); CuEq is reported per
metallurgical domain with the same recoveries. Unclassified material is waste to the shell.

Statement (`outputs/estimation/resource_report.md`, `resource_statement.csv`), inside the shell and
above the NSR cut-off, rounded to two significant figures (tonnes, NSR, metal) and two decimals
(grades) with the shared `significant` helper:

| Metallurgical domain | Class | Tonnes (Mt) | Cu (%) | Au (g/t) | CuEq (%) | NSR (US$/t) | Cu (kt) | Au (koz) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| hypogene | Indicated | 150 | 0.25 | 0.22 | 0.39 | 28 | 380 | 1100 |
| hypogene | Inferred | 12 | 0.32 | 0.24 | 0.47 | 34 | 38 | 94 |
| supergene | Indicated | 12 | 0.41 | 0.20 | 0.53 | 35 | 51 | 77 |
| All | Indicated | 170 | 0.26 | 0.22 | 0.40 | 28 | 430 | 1200 |
| All | Inferred | 12 | 0.32 | 0.24 | 0.47 | 34 | 38 | 94 |
| All | Total | 180 | 0.26 | 0.22 | 0.41 | 29 | 470 | 1300 |

The shell holds about 710 Mt in the ground, of which 180 Mt is reported (strip ratio 2.9); its
undiscounted value is about US$2,100 M under the illustrative economics. The NSR cut-off of US$9/t
reaches lower-grade hypogene material than a 0.2 % Cu cut-off would, so the reported grade is lower
and the tonnage higher than in the unconstrained table below.

**Unconstrained sensitivity** (every classified block, without the shell or the NSR cut-off; a
sensitivity, not the statement):

| Cu cut-off | Tonnes (Mt) | Cu (%) | Au (g/t) | Contained Cu (kt) | Contained Au (koz) |
|---:|---:|---:|---:|---:|---:|
| 0.2 % | 115 | 0.36 | 0.30 | 418 | 1,120 |
| 0.3 % | 65.9 | 0.45 | 0.36 | 297 | 762 |
| 0.4 % | 35.9 | 0.54 | 0.42 | 194 | 480 |

At 0.2 % Cu the Indicated part is 40.4 Mt at 0.34 % Cu and 0.33 g/t Au; the stock holds 63.2 Mt
(Indicated + Inferred) at 0.34 % Cu. The resource is smaller than before the data-realism changes
(113.9 Mt at 0.364 % Cu): the supergene blanket is now thin and patchy (2,000 estimated blocks
instead of tens of thousands), the leached cap strips copper, and the late low-grade phase dilutes
the stock. The tonnage still uses the assumed densities above; the measured densities in the
`density` table (mean 2.69 t/m3) are not yet used. The grade-tonnage curve and the comparison with the 422
USGS porphyry deposits of OFR 2008-1155 (tonnage against Cu grade, public data from
`data/external/`) are in `outputs/estimation/grade_tonnage_curve.png` and `grade_tonnage_vs_ofr.png`:
the synthetic deposit falls inside the cloud of real porphyry deposits, which only shows that its size
and grade are plausible.

Report disclaimer, repeated at the top of the report: synthetic and fictional, illustrative only,
not JORC 2012 / KCMI 2017 compliant, no Competent Person.

## 10. Limitations

- **Synthetic data.** The generator knows the answer; real deposits have structure the generator does
  not. Good agreement with the truth shows the workflow works, not that a real deposit would behave the
  same.
- **The mean gate checks the estimator, not the geology.** It compares OK with the NN mean; both inherit
  the domain model, so the stock bias passes the gate while sitting 13 % above the true mean.
  Cell declustering is sensitive to the clustering direction and to thin domains and is kept only as a
  diagnostic (ADR-0007).
- **Part of the halo continuity is a trend.** The standardised variograms, the unfolding of the
  sheets and the fans remove the physically meaningless ranges, but the halo major range (514 m) still
  carries the decay of grade away from the stock. A trend model (universal kriging or a
  distance-to-stock covariate) would be the next step.
- **Only the stock contact is profiled.** The POR/HALO contact is soft on the evidence of its grade
  profile; the weathering boundaries and the dyke stay hard by assumption (process boundaries and a
  barren post-mineral dyke), without a profile of their own.
- **Domain error propagates.** The stock is over-modelled (precision 0.77) and its grade is biased
  high where the model puts stock in place of host rock; the soft boundary only helps near the
  contact.
- **A parent estimate covers the whole parent cell.** Sub-blocks fix the volume at a contact, not the
  grade: a sub-block at the edge of its domain carries the estimate of the whole parent cell, kriged
  from that domain's composites. No change-of-support correction to a selective mining unit is applied; the
  grade-tonnage curve is a curve of estimated blocks.
- **The pit shell is a test of reasonable prospects, not mine planning.** One shell, illustrative
  economics, an overall 45 degree slope, no discounting, no nested shells, no schedule, and no
  dilution or ore loss.
- **Classification is illustrative.** It uses spacing and slope of regression, smoothed into
  contiguous volumes; no geological continuity assessment, no QA/QC confidence, no density
  measurements and no metallurgical test work, so it is not a reporting-code classification.
- **AC5**: no published numeric desurvey example was verified (Section 3).
