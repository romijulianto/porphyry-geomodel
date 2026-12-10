# Methodology

Audience: a geologist or resource-estimation practitioner who wants to know what was done to the
data, why, and how far the numbers can be trusted. Everything here is **synthetic and fictional**
(the Bukit Hijau porphyry Cu-Au deposit; the location is not real). The workflow is real; the
numbers are illustrative only and are **not** a JORC Code (2012) or KCMI Code (2017) estimate: no
Competent Person has reviewed them.

Reproduce everything with `pgm all --config configs/default.yaml` (the estimation step alone takes
about 4 minutes). `configs/ci-small.yaml` runs the same chain on a small deposit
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
| density | 5,686 | Archimedes; 289 wax-coated: core from the porous leached and oxide zones is waxed before weighing, whatever its density |
| seqcu | 139 | CuT, CuAS, CuCN; oxide and supergene samples with measurable copper (five of them lie in rock logged hypogene at the base of the blanket) |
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

**Samples are split at logged contacts** (`domain.compositing`). The domain of a composite is
the logged lithology and weathering code of its interval. A sample that straddles a logged
contact (801 of the 28,937 curated samples, 2.8 %) is cut at the contact into two pieces, and
each piece keeps the grade of the whole sample, because an assay cannot be divided: the sample
grade is assigned to both sides of the contact over the length of each piece, and the metal
(grade x length) is conserved. The pieces of one logged domain are then cut into **4 m**
length-weighted composites starting at the contact, so no composite crosses a logged contact. A
residual shorter than half the composite length is merged to its neighbour; a composite with
less than half its length covered by assays has no grade. Below-detection values enter at half
the detection limit.

**Composite length (AC26).** 4 m is two 2 m samples where a run starts on a sample boundary;
below a contact logged inside a sample the composite edges no longer fall on sample edges. 4 m
is at most half the 10 m bench and block height (every bench holds two or more composites, so the vertical
discretisation of a block is informed), and the lag of the downhole variogram that fixes the nugget
(Section 7). The lengths of the 13,818 composites used run from 2.0 to 5.5 m (median 4.0 m); 343 are
shorter than 4 m (the last composite before a contact or the end of a hole). A composite
shorter than 2 m is a sliver between two logged contacts and is excluded from estimation:
994 of them, almost all made by the logging errors near contacts (ADR-0014). Against the true
log, only 41 % of the 156 slivers logged as supergene are supergene, so they are mostly
misclassified core, not thin real units. The others carry their length as a weight in every
statistic and in declustering (`outputs/estimation/eda_report.md`, `composite_lengths.png`).

**Top-cut (AC25).** The top-cut is chosen per estimation domain and element from the evidence, not
at a fixed percentile: the log-probability plot (a line fitted to the P50-P95 main population; a cap
only where the upper tail rises more than 0.5 log units above it), the decile analysis (a cap if the
top percentile holds more than 10 % of the metal, or the top decile more than 40 % with a top
percentile above twice the 98-99th percentile) and the cutting curve, metal removed against the cap
(`outputs/estimation/top_cut/top_cut_<domain>.png`, `top_cut.csv`).

| Domain | CV Cu / Au | Top decile metal Cu / Au | Top percentile metal Cu / Au | Tail departure | Cap | Samples cut | Metal removed |
|---|---|---|---|:--:|---|---:|---:|
| POR_HYP | 0.53 / 0.52 | 21.6 / 21.1 % | 2.9 / 3.0 % | no | none | 0 | 0 % |
| HALO_HYP | 1.10 / 0.98 | 37.3 / 33.0 % | 7.6 / 7.0 % | no | none | 0 | 0 % |
| SUPERGENE | 1.16 / 0.77 | 38.2 / 29.9 % | 6.4 / 3.5 % | no | none | 0 | 0 % |
| OXIDE | 0.89 / 0.67 | 30.9 / 26.1 % | 6.0 / 4.0 % | no | none | 0 | 0 % |
| LEACHED | 1.02 / 0.54 | 33.5 / 22.1 % | 7.2 / 3.1 % | no | none | 0 | 0 % |

No domain has an outlier population: the upper tails stay on the main lognormal line, the top
percentile holds 2.9-7.6 % of the metal and the top decile at most 38 %. So no top-cut is
applied. The fixed 99.5th-percentile caps used before removed metal without such evidence; the
composite file still carries them, for display only (TD-016).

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
fault. The fault is therefore an input to the modeller (`modelling.model.fault`), not something
GemPy finds.

**Where the fault comes from (spec 004 AC73, ADR-0024).** The plane is interpreted from the logs
before modelling, as a geologist would: core runs of fresh rock with recovery below 75 % and RQD
below 30 % are fault rock, a robust (least-median-of-squares) plane is fitted through them, and
the throw is the step of one plane fitted to the host-contact picks on both sides. **The
generator's true fault, like the rest of the true field, is never an input to modelling**; it is
read only to audit the result. On the default data the interpretation is accepted (382 broken
runs in 26 holes, plane RMS 4.6 m; dip 70.5 deg toward N045, throw 34.4 m) and lands within
0.6 deg, 0.8 m and 0.7 m of the generator's plane: synthetic core marks the fault more clearly
than real core would. When the interpretation fails its checks, the model uses a stated plane
if one is configured, else no fault (ci-small: 16 holes, rejected, no fault).

`pgm model` also rebuilds the model with the fault moved one parameter at a time and reports the
agreement (`outputs/model/fault_sensitivity.md`):

| Variant | Lithology vs logs | vs truth | Accuracy within 50 m of the fault | Host F1 near the fault |
|---|---:|---:|---:|---:|
| Interpreted | 97.36 % | 98.42 % | 99.62 % | 0.997 |
| Dip -10 / +10 deg | 97.22 / 97.13 % | 98.27 / 98.16 % | 98.48 / 98.37 % | 0.986 / 0.986 |
| Position -25 / +25 m | 97.07 / 97.11 % | 98.09 / 98.16 % | 97.73 / 97.87 % | 0.978 / 0.978 |
| Throw -15 / +15 m | 96.84 / 96.95 % | 97.32 / 97.84 % | 97.98 / 97.82 % | 0.980 / 0.979 |
| No fault | 96.25 % | 96.74 % | 95.98 % | 0.957 |

The headline agreement hardly moves (at most 1.1 points), so it cannot tell a good fault from a
plausible wrong one; the accuracy near the fault can (1-2 points for a wrong position or throw,
almost 4 without a fault). The stock is not displaced by the fault, so its F1 does not move.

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
| Lithology, all 120 holes (15,451 composites) | 97.36 % | 98.42 % |
| Lithology, 24 held-out holes (every fifth hole removed and refitted) | 96.51 % | 97.53 % |
| Weathering zone, all holes | 97.23 % | 98.08 % |

The composites whose logged code differs from the true one are 1.28 % for lithology and 2.78 % for
weathering. The weaker weathering zones are the thin, patchy ones (against the truth: oxide 80.4 %,
supergene 72.5 %, leached 97.8 %, hypogene 99.4 %). On points sampled within 100 m of the picks the
lithology accuracy against the true geometry is 97.9 %; the stock (porphyry, with its phases and
breccia) has precision 0.75, recall 0.98, **F1 0.85 and IoU 0.74**, so the modelled stock is
still generous, as in Section 8. The topography RMSE is 24.1 m (it was 5.3 m on the old, gentle
ground): 120 collars constrain a ridge-and-valley surface with about 200 m of relief only
loosely. The ci-small configuration (16 holes) passes the agreement gate too (97.4 % against the
logs, 99.0 % against the truth), although its stock is poorly resolved (F1 0.52).

**Stock gate (spec 004 AC74).** The all-unit agreement is dominated by the host rocks, which fill
most of the volume: it stays near 98 % even when the stock is a third too large. So `pgm model`
also exits 1 when the stock F1 against the true stock falls below `min_stock_f1`, next to the
AC7 agreement gate (unchanged at 90 %). The threshold is 0.80 on the default data: about 6 %
below the measured 0.847, so a regression of the stock geometry fails while the run-to-run
movement of the interpretation (0.847-0.849 across the fault variants) does not. It is a
regression gate set from the current result, not a quality target: a stock with precision 0.75
is still a known weakness (TD-007). ci-small (16 holes) resolves the stock outline poorly (F1
0.516, IoU 0.348) and carries its own gate, 0.48, set the same way.

## 6. Estimation domains and exploratory analysis

Estimation domains come from the lithology and weathering codes (`outputs/estimation/eda_report.md`):

| Domain | Meaning | Composites | Holes | Cu mean / declustered (%) | Cu CV | Cu-Au r |
|---|---|---:|---:|---|---:|---:|
| POR_HYP | porphyry stock (with its phases and breccia), hypogene | 1,946 | 40 | 0.329 / 0.311 | 0.53 | 0.78 |
| HALO_HYP | host-rock halo, hypogene | 11,027 | 118 | 0.035 / 0.027 | 1.10 | 0.90 |
| SUPERGENE | supergene blanket (thin, patchy) | 87 | 38 | 0.075 / 0.060 | 1.16 | 0.81 |
| OXIDE | oxide zone | 367 | 107 | 0.020 / 0.018 | 0.89 | 0.56 |
| LEACHED | leached cap | 392 | 75 | 0.006 / 0.006 | 1.02 | 0.18 |
| WASTE | barren dyke | 596 | n/a | not estimated | | |

The weathering domains (leached, oxide, supergene) are taken as such wherever they occur, whatever
the underlying lithology; the hypogene zone is split by lithology into the stock and the halo.
A weathering zone overprints the host, so a leached, oxide or supergene block belongs to that domain whatever its
lithology, and the dyke wins over everything. The three main domains (POR_HYP, HALO_HYP, SUPERGENE) carry
the acceptance gate; the thin oxide and leached sheets are reported but not gated. The supergene
blanket is now thin and patchy: 87 composites in 38 holes remain once the slivers are
excluded (Section 4), too few for a variogram of its own (Section 7).

**Contact analysis and boundaries (AC30, ADR-0009, ADR-0017).** The grade of the stock and halo
composites is profiled against the signed along-hole distance to the stock contact, in the holes
that cross it (8 m bins up to 80 m on each side; `outputs/estimation/contact_profile.png`,
`contact_report.md`). The rule: a hard boundary where the step in grade at the contact is at least
half the contrast between the far-field means of the two domains; otherwise a soft boundary, with
the sharing distance set by how far the gradational zone reaches (the farthest bin, on the shorter
side, whose mean is still closer to the contact mean than to its own far-field mean); a soft
boundary that would share nothing is reported as hard. The step at the stock contact is
-0.111 % Cu, 39 % of the far-field contrast of -0.284 % Cu, so the step alone would
allow a soft boundary; but the stock bin next to the contact is already closer to the stock's far
mean than to the contact mean, so no bin qualifies and **the POR/HALO boundary is hard**: each
domain is estimated from its own composites. This matches how the generator builds the contact
(a step of half the inside grade over 6 m, then a gradational halo; ADR-0014). The weathering
boundaries stay **hard** (a block is estimated only from composites of its own weathering domain),
and the dyke is a hard boundary treated as waste (it is neither estimated nor does it feed any
neighbour).

**Declustering.** The pad drilling is denser in the core than in the halo, so the raw composite mean
overstates the mean grade (for example HALO_HYP Cu 0.035 % raw against 0.027 % declustered).
Cell declustering is implemented in-house: each composite gets a weight inversely proportional to
the number of composites in its cell; to remove the dependence on the grid origin the weights are
averaged over 16 shifted grids; the cell size is chosen from 20-200 m by the minimum declustered
mean rule. The chosen cell is **200 m, the upper limit of the candidate range, in all ten domain and
element pairs**: the declustered mean decreases monotonically with the cell size. This is a known
weakness of the minimum-mean rule when the data are clustered along one direction and the domains
are thin shells. The cell-declustered values are therefore a secondary diagnostic, not the
acceptance reference (ADR-0007, Section 8).

**Cu-Au correlation** is high in the hypogene and supergene domains (0.78 in the stock,
0.90 in the halo, 0.81 in the supergene blanket) and falls in the oxide zone (0.56) and
the leached cap (0.18), where the generator makes copper mobile while gold stays (ADR-0014). Cu and
Au are estimated separately, each with its own variogram, so the lower correlation costs nothing
here, but a co-estimation or a Cu-for-Au proxy would be wrong in the leached and oxide zones.

## 7. Variography and kriging

All numbers: `outputs/estimation/variograms/` (one JSON, one PNG per domain and element, and
`variogram_models.csv`) and `kna_report.md`. The decisions are recorded in ADR-0008 (variography),
ADR-0009 (parent block, neighbourhood, contact) and ADR-0017 (borrowed models).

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
set below the measurement error that the field duplicates falling in the domain imply (their
relative error variance, divided by the two samples a composite averages). No domain has a zero
nugget (0.015 to 0.885 of the variance); the fit of the directional variograms does not move it.

**Orientation (AC28).** Variogram fans, not a fixed azimuth: a horizontal fan every 15 degrees gives
the azimuth of greatest continuity (mean of the standardised variogram over the lags up to 100 m),
a fan in the vertical plane of that azimuth gives the plunge, and a fan across the major axis gives
the rotation of the semi-major axis. Gold uses the copper orientation of its domain, unless the
gold variogram fails the acceptance criteria there and passes in its own orientation (on the default
data only leached gold does). A fan orientation is kept only when a model fitted in it passes the
acceptance criteria; otherwise the geological orientation (N315, flat) is used. On the default data
every fitted model passes in a fan orientation.

**Thin sheets (AC28).** The supergene, oxide and leached domains are sheets (median intersected
thickness below 60 m): a vertical range in elevation would only measure the sheet thickness. Their
coordinates are unfolded, `z' = z - base(x, y)`, with the base of the sheet interpolated in plan
(inverse distance squared over the 8 nearest holes) from the bottom of the deepest composite of
each hole, so the vertical axis measures the position in the sheet; the
orientation is flat (a horizontal fan only), and the across-sheet range is bounded by the
90th-percentile thickness. Where the across-sheet variogram does not reach the sill within the
sheet, the structure is zonal (range shown as `inf`): the grade is continuous across the sheet and
the model claims no physical range there.

**Small domains borrow a model (ADR-0017).** A domain with fewer than 150 composites borrows the
model of the fitted domain of the same geometry (sheet or body) drilled by the most holes: the
holes, not the composites down a hole, inform the lateral ranges. The borrower keeps the donor's
shape (relative nugget, ranges, orientation), its nugget and sills are rescaled to its own
variance, and a borrowing sheet is unfolded against its own base. The supergene (87 composites)
borrows the oxide model (107 holes, against 75 for the leached cap); fitted on its own, its Cu
variogram fails the misfit criterion (0.27 against 0.10) in the fan and in the geological
orientation. `variogram_models.csv` marks the acceptance of a borrowed model as the donor's.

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
| POR_HYP | Cu | 90 / 60 / 90 | 0.062 | downhole | 0.96 (114 / 76 / 33) | 0.070 | pass |
| POR_HYP | Au | 90 / 60 / 90 | 0.062 | downhole | 0.98 (170 / 78 / 52) | 0.055 | pass |
| HALO_HYP | Cu | 330 / 60 / 105 | 0.022 | downhole | 0.99 (343 / 317 / 152) | 0.071 | pass |
| HALO_HYP | Au | 330 / 60 / 105 | 0.022 | downhole | 1.02 (301 / 283 / 143) | 0.097 | pass |
| SUPERGENE | Cu | 75 (unfolded) | 0.447 | downhole | 0.70 (248 / 407 / inf) | 0.094 | borrowed (OXIDE) |
| SUPERGENE | Au | 75 (unfolded) | 0.015 | duplicates | 1.18 (269 / 540 / inf) | 0.066 | borrowed (OXIDE) |
| OXIDE | Cu | 75 (unfolded) | 0.447 | downhole | 0.70 (248 / 407 / inf) | 0.094 | pass |
| OXIDE | Au | 75 (unfolded) | 0.015 | duplicates | 1.18 (269 / 540 / inf) | 0.066 | pass |
| LEACHED | Cu | 150 (unfolded) | 0.885 | downhole | 0.14 (321 / 152 / inf) | 0.039 | pass |
| LEACHED | Au | 105 (unfolded) | 0.055 | downhole | 0.42 (319 / inf / inf) + 0.72 (319 / 19 / inf) | 0.100 | pass |

All 8 fitted models pass. The stock Cu major axis points east (azimuth 90) and plunges
60 degrees, with ranges of 114 / 76 / 33 m. The halo is N330, plunging 60, and long
(343 / 317 / 152 m): part of that continuity is the trend of grade decaying away from the stock
(Section 10). The nugget is 2-6 % of the variance in the stock and the halo, but 45 % for oxide
copper and 88 % for leached copper, where the generator adds independent scatter to mobile copper
(ADR-0014).

**Kriging neighbourhood analysis (AC29).** The parent block, the neighbourhood and the
discretisation are chosen by ordinary kriging of test positions in the stock and the halo (Cu,
500 positions per domain) and four sweeps, each fixing the winner of the previous one: parent size,
largest neighbourhood, smallest neighbourhood, discretisation. Metrics: slope of regression,
kriging efficiency (BV - KV) / BV, the weight simple kriging gives to the mean, and the sum of the
negative weights.

| Parent (m) | Slope (mean) | Kriging efficiency | SK weight of the mean |
|---|---:|---:|---:|
| 10 x 10 x 10 | 0.892 | 0.647 | 0.150 |
| **20 x 20 x 10** | **0.883** | **0.665** | **0.158** |
| 30 x 30 x 10 | 0.870 | 0.661 | 0.171 |
| 40 x 40 x 10 | 0.849 | 0.642 | 0.190 |
| 50 x 50 x 10 | 0.828 | 0.622 | 0.202 |
| 60 x 60 x 10 | 0.802 | 0.585 | 0.226 |

The rule takes the smallest parent whose efficiency is within 0.005 of the best: **20 x 20 x 10 m**
(efficiency 0.665, the best of the candidates). The efficiencies are lower than on the old,
smoother data (about 0.85): the realistic grade is less continuous. At most **24** composites
(slope 0.883 against 0.884 with 32; 0.821 with 8); at least **4** (estimates
599 of the 609 test blocks that the most permissive minimum estimates, above the 95 % floor).
Discretisation **5 x 5 x 2**: the block variance is within 1 % of the finest candidate
(2 x 2 x 1 is 9.9 % off).

**Local ordinary kriging** (`LocalOrdinaryKriging`, own implementation behind the `GradeEstimator`
port):

- Support: each 20 x 20 x 10 m parent cell is estimated once per domain it contains, as the
  average of its 5 x 5 x 2 discretisation points. The 10 m sub-blocks keep the volume: a sub-block
  inherits the estimate of its parent cell **in its own domain**, so a parent cell that straddles a
  contact carries two estimates, each over the right volume (AC29).
- Search: an ellipsoid oriented like the variogram (azimuth, plunge, rotation), radii equal to the
  fitted ranges clipped to 100-300 m; blocks with no composite within 150 m are not estimated;
  4-24 composites, at most 4 per drillhole. Thin sheets are searched in the unfolded frame.
- 614,091 sub-blocks are estimated; the whole estimate step (variography, neighbourhood
  analysis, kriging and validation) takes about 4 minutes.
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
| POR_HYP | Cu % | 0.317 | 0.324 | -2.3 % | pass | 0.267 | -2.5 % |
| POR_HYP | Au g/t | 0.273 | 0.269 | +1.5 % | pass | 0.240 | +1.1 % |
| HALO_HYP | Cu % | 0.024 | 0.024 | +0.1 % | pass | 0.024 | +0.3 % |
| HALO_HYP | Au g/t | 0.034 | 0.034 | -0.5 % | pass | 0.034 | +0.0 % |
| SUPERGENE | Cu % | 0.054 | 0.058 | -6.2 % | **FAIL** | 0.039 | -8.8 % |
| SUPERGENE | Au g/t | 0.039 | 0.042 | -7.2 % | **FAIL** | 0.038 | -7.9 % |
| OXIDE | Cu % | 0.018 | 0.018 | +1.6 % | not gated | 0.018 | +1.8 % |
| OXIDE | Au g/t | 0.039 | 0.039 | +1.9 % | not gated | 0.041 | +1.8 % |
| LEACHED | Cu % | 0.006 | 0.006 | -3.2 % | not gated | 0.007 | -4.5 % |
| LEACHED | Au g/t | 0.036 | 0.036 | -0.3 % | not gated | 0.038 | -0.6 % |

**Status: met in the stock and the halo (within 2.3 %), missed in the supergene blanket**
(OK -6.2 % for Cu and -7.2 % for Au against NN; ADR-0017, TD-017). The thin sheets that
are not gated stay within 3.2 %. The supergene miss is not tuned away: varying the nugget, the
largest neighbourhood (8 to 24 composites), the search radius (150 to 300 m) and the orientation
leaves it between -4 % and -10 % with no principled setting that brings both metals inside 5 %.
The cause is data density: 87 composites in 38 holes, and two isolated composites own about a
third of the estimated volume as nearest-neighbour polygons. Of the two, OK is closer to the truth
(mean 0.054 against NN 0.058 and a true 0.039 % Cu; RMSE 0.047 against 0.059 % Cu). The
pipeline reports a gate miss as a warning (unchanged behaviour); the threshold is unchanged. The
**secondary diagnostic** is the cell-declustered composite mean (cell size 200 m, see Section 6):
against it the informed OK blocks differ by -7.1 % (leached Au) to +4.9 %
(supergene Cu). In the stock both OK and NN are above the true mean (0.317 and 0.324 against
0.267 % Cu): see the stock bias below.

**Swath plots (AC31)** in X, Y and Z (40 m slices) are in `outputs/estimation/swaths/`, one per
main domain and element plus all-domain Cu and Au. They show **informed blocks only** (Inferred or
better), the OK and NN (declustered) means and the composite mean of each slice, with the number of
composites per slice as bars, so a slice that departs on two composites reads as such. A visual
check section and plan (composites over blocks) are `visual_check_section.png` and
`visual_check_plan.png`.

**Error against the true field at block support (AC31).** The generator's 10 m true grade is averaged
over the sub-blocks of each parent cell and domain, the volume that carries one estimate, and each
estimate is compared with that average: like-for-like support, so the RMSE contains no change of
support from point to block (validation only; the truth is never used to estimate).

| Domain | Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |
|---|---|---:|---:|---:|---:|---:|---:|
| ALL | Cu (%) | 0.0369 | 0.0456 | 0.0368 | +0.0030 | +0.0033 | 0.87 |
| ALL | Au (g/t) | 0.0302 | 0.0374 | 0.0309 | +0.0023 | +0.0022 | 0.89 |
| POR_HYP | Cu (%) | 0.1504 | 0.1857 | 0.1487 | +0.0529 | +0.0581 | 0.55 |
| HALO_HYP | Cu (%) | 0.0129 | 0.0162 | 0.0136 | +0.0002 | +0.0001 | 0.85 |
| SUPERGENE | Cu (%) | 0.0471 | 0.0593 | 0.0472 | +0.0156 | +0.0191 | 0.73 |
| OXIDE | Cu (%) | 0.0167 | 0.0196 | 0.0168 | +0.0006 | +0.0002 | 0.44 |
| LEACHED | Cu (%) | 0.0135 | 0.0146 | 0.0136 | -0.0017 | -0.0014 | 0.20 |

OK beats NN in every domain and element (19 % lower RMSE for Cu over all domains): the second AC9
criterion is met. IDW is as good as OK overall; it is a check, not the estimator, and has no
variance or slope to classify with. The stock correlation is only 0.55: the late low-grade
phase and the breccia are logged and estimated as stock but are not modelled (ADR-0014), so the
stock domain mixes three grade populations.

**Leave-one-hole-out cross-validation (AC31).** Each hole is removed in turn and its composites are
re-estimated by OK at point support from the other holes of the domain, with the same model and
search. The slope is the regression of the composite grade on its estimate (1 = no conditional bias).

| Domain | Element | Composites | Mean error | RMSE | r | Slope |
|---|---|---:|---:|---:|---:|---:|
| POR_HYP | Cu (%) | 1,946 | -0.0086 | 0.1439 | 0.58 | 0.86 |
| POR_HYP | Au (g/t) | 1,946 | -0.0002 | 0.1229 | 0.67 | 0.92 |
| HALO_HYP | Cu (%) | 10,958 | +0.0010 | 0.0163 | 0.91 | 0.99 |
| HALO_HYP | Au (g/t) | 10,958 | +0.0010 | 0.0216 | 0.87 | 0.98 |
| SUPERGENE | Cu (%) | 87 | -0.0038 | 0.0496 | 0.85 | 1.32 |
| SUPERGENE | Au (g/t) | 87 | -0.0015 | 0.0258 | 0.71 | 1.00 |
| OXIDE | Cu (%) | 367 | -0.0001 | 0.0134 | 0.66 | 0.98 |
| OXIDE | Au (g/t) | 367 | -0.0002 | 0.0159 | 0.85 | 0.99 |
| LEACHED | Cu (%) | 391 | +0.0003 | 0.0059 | 0.33 | 0.79 |
| LEACHED | Au (g/t) | 392 | -0.0000 | 0.0109 | 0.85 | 0.94 |

The mean errors are small. In the stock and the halo the slopes are 0.86-0.99: a mild
conditional bias in stock copper (high estimates slightly too high). The slopes run from
0.79 (leached Cu, where most of the variance is nugget) to 1.32 (supergene Cu, 87 composites and a borrowed
model).

**Stock bias.** In the stock the OK mean is 0.317 % Cu against a true 0.267 % (block-support
bias +0.053 % Cu; NN +0.058). The cause is the geological model, not the kriging: the modelled
stock is too generous (precision 0.75), so blocks are assigned to the stock, the richest domain,
where the truth is host rock with a lower grade; and the late low-grade phase is estimated as
stock. The contact is hard on this data (Section 6), so no sample sharing changes it; estimation
cannot repair stock volume far from any contact (TD-007, TD-011).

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
bench by bench, over a window that reaches the width of a parent cell on each side (5 x 5
sub-blocks with the 20 m parent of the default data), two passes; a tie keeps the block's own class and unestimated blocks do not vote. Isolated
blocks of another class inside a volume disappear.

A block within 70 m (`low_confidence_radius_m`) of a hole whose orientation is only the planned one
(`survey_confidence = LOW`, Section 2) is capped at Inferred, whatever the rules above give: the
position of such a hole is not measured.

**Density (ADR-0017).** Tonnage is block volume x dry bulk density. Each Archimedes measurement
of the curated density table (wax-coated where the rock is porous) takes the estimation domain of
the logged interval at its midpoint; a domain with at least 30 measurements
(`estimation.resource.density_min_measurements`) uses their mean, a domain with fewer keeps its
assumed density, and the report says which applies.

| Estimation domain | Measurements | Mean (t/m3) | Used | Assumed value it replaces (t/m3) |
|---|---:|---:|---|---|
| POR_HYP | 781 | 2.74 | measured | 2.65 (porphyry) |
| HALO_HYP | 4,392 | 2.72 | measured | 2.7 / 2.6 (andesite / volcaniclastics) |
| SUPERGENE | 37 | 2.57 | measured | 2.5 |
| OXIDE | 129 | 2.26 | measured | 2.4 |
| LEACHED | 149 | 2.05 | measured | 2.3 |
| WASTE | 198 | 2.69 | measured | 2.7 (dyke) |

Every domain has enough measurements, so every tonnage uses measured density. The weathered
domains are much lighter than the assumed values (leached 2.05 against 2.3 t/m3), and the
hypogene rock slightly heavier. The dyke is waste and does not enter the statement.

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
| hypogene | Indicated | 67 | 0.24 | 0.24 | 0.40 | 28 | 160 | 520 |
| hypogene | Inferred | 10.0 | 0.35 | 0.31 | 0.55 | 39 | 35 | 98 |
| hypogene | Total | 77 | 0.25 | 0.25 | 0.42 | 30 | 200 | 620 |
| supergene | Indicated | 0.62 | 0.18 | 0.10 | 0.24 | 15 | 1.1 | 2.0 |
| supergene | Inferred | 0.21 | 0.13 | 0.12 | 0.20 | 13 | 0.27 | 0.78 |
| supergene | Total | 0.82 | 0.16 | 0.11 | 0.23 | 15 | 1.3 | 2.8 |
| All | Indicated | 68 | 0.24 | 0.24 | 0.40 | 28 | 160 | 520 |
| All | Inferred | 10 | 0.34 | 0.30 | 0.54 | 39 | 35 | 99 |
| All | Total | 78 | 0.25 | 0.25 | 0.41 | 30 | 200 | 620 |

The shell holds about 510 Mt in the ground, of which 78 Mt is reported (strip ratio 5.5); its
undiscounted value is about US$580 M under the illustrative economics. The NSR cut-off of US$9/t
reaches lower-grade hypogene material than a 0.2 % Cu cut-off would, so the reported grade is lower
than in the unconstrained table below. The supergene blanket, thin and patchy, contributes
0.82 Mt of the 78 Mt, and its estimate misses the mean gate (Section 8).

**Unconstrained sensitivity** (every classified block, without the shell or the NSR cut-off; a
sensitivity, not the statement):

| Cu cut-off | Tonnes (Mt) | Cu (%) | Au (g/t) | Contained Cu (kt) | Contained Au (koz) |
|---:|---:|---:|---:|---:|---:|
| 0.2 % | 62.6 | 0.34 | 0.31 | 215 | 619 |
| 0.3 % | 32.5 | 0.43 | 0.38 | 140 | 394 |
| 0.4 % | 18.3 | 0.50 | 0.42 | 90.9 | 246 |

At 0.2 % Cu the Indicated part is 36.5 Mt at 0.35 % Cu and 0.33 g/t Au; the stock holds
59.5 Mt (Indicated + Inferred) at 0.35 % Cu. The grade-tonnage curve and the comparison with
the 422 USGS porphyry deposits of OFR 2008-1155 (tonnage against Cu grade, public data from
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
  the domain model, so the stock bias passes the gate while sitting 19 % above the true mean.
  Cell declustering is sensitive to the clustering direction and to thin domains and is kept only as a
  diagnostic (ADR-0007).
- **The supergene misses the mean gate** on the default data (Section 8, TD-017): 87 composites in
  38 holes and a borrowed model do not support a 5 % global check. OK is closer to the truth than
  NN, and the threshold is not changed to hide the miss.
- **Part of the halo continuity is a trend.** The standardised variograms, the unfolding of the
  sheets and the fans remove the physically meaningless ranges, but the halo major range (343 m) still
  carries the decay of grade away from the stock. A trend model (universal kriging or a
  distance-to-stock covariate) would be the next step.
- **Only the stock contact is profiled.** The POR/HALO contact is hard on the evidence of its grade
  profile; the weathering boundaries and the dyke stay hard by assumption (process boundaries and a
  barren post-mineral dyke), without a profile of their own.
- **Domain error propagates.** The stock is over-modelled (precision 0.75) and its grade is biased
  high where the model puts stock in place of host rock. The late phase `PO2` and the breccia `BRX`
  are estimated as stock, and the fault is handled by unfaulting the picks, not as a fault object
  (TD-011).
- **Slivers are excluded.** 994 composites shorter than 2 m, mostly logging errors near contacts,
  are not used; a real unit thinner than 2 m would be lost the same way.
- **A parent estimate covers the whole parent cell.** Sub-blocks fix the volume at a contact, not the
  grade: a sub-block at the edge of its domain carries the estimate of the whole parent cell, kriged
  from that domain's composites. No change-of-support correction to a selective mining unit is applied; the
  grade-tonnage curve is a curve of estimated blocks.
- **The pit shell is a test of reasonable prospects, not mine planning.** One shell, illustrative
  economics, an overall 45 degree slope, no discounting, no nested shells, no schedule, and no
  dilution or ore loss.
- **Classification is illustrative.** It uses spacing and slope of regression, smoothed into
  contiguous volumes and capped at Inferred near the two holes without a survey; no geological
  continuity assessment, no QA/QC confidence and no metallurgical test work, so it is not a
  reporting-code classification. The density threshold (30 measurements per domain) is a judgement.
- **AC5**: no published numeric desurvey example was verified (Section 3).
