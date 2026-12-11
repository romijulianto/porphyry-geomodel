# Methodology

Audience: a geologist or resource-estimation practitioner who wants to know what was done to the
data, why, and how far the numbers can be trusted. Everything here is **synthetic and fictional**
(the Bukit Hijau porphyry Cu-Au deposit; the location is not real). The workflow is real; the
numbers are illustrative only and are **not** a JORC Code (2012) or KCMI Code (2017) estimate: no
Competent Person has reviewed them.

Reproduce everything with `pgm all --config configs/default.yaml` (the model step takes about
6 minutes with its fault-sensitivity rebuilds, the estimation step about 5). `configs/ci-small.yaml` runs the same chain on a small deposit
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
| collar, survey | 122, 1,974 | 120 holes plus 2 duplicate-collar defects; planned orientation on every collar. Collars are delivered as SRGI2013 / UTM 50S GNSS fixes with ellipsoidal height, epoch, method and accuracy; the mine grid comes from the fitted Helmert transformation and the RL from the geoid on load. Survey stations carry the reading in the instrument's own north (magnetic, true or grid) with the instrument, date, declination applied and, for magnetic tools, the measured total field and dip; they are converted to the mine grid on load (ADR-0021) |
| sample | 28,952 | One row per physical sample interval; 47 are `NS` (not sampled: core loss in the leached cap) |
| dispatch | 30,399 | A sample sent to a laboratory batch (laboratory, method, date): the routine batch, 52 re-assay samples sent again, about 5 % of the pulps (1,442) sent to a second laboratory |
| result | 61,954 | One row per analysis of one element: 57,810 original, 104 re-assay, 2,884 umpire and 1,156 laboratory-repeat results, each with unit, detection limit, method, batch, certificate and dates (ADR-0031) |
| lithology, alteration | 1,778, 1,215 | logged with errors near contacts (see below); alteration zoned potassic -> phyllic -> argillic with a propylitic halo |
| recovery | 18,854 | core recovery and RQD per 3 m run (mean recovery 94.8 %, mean RQD 79.8 %; low in the leached cap) |
| density | 5,686 | Archimedes; 289 wax-coated: core from the porous leached and oxide zones is waxed before weighing, whatever its density |
| seqcu | 139 | CuT, CuAS, CuCN; oxide and supergene samples with measurable copper (five of them lie in rock logged hypogene at the base of the blanket) |
| multielement | 28,905 | Mo (ppm) and S (%) |
| qc, crm | 5,065, 3 | CRMs, blanks and three duplicate types (field, coarse, pulp), numbered inside the routine ticket sequence |

**Logging is imperfect.** The logs are generated from the truth with a configurable
misclassification rate in the 3 m next to a contact (defaults: 20 % lithology, 35 % weathering,
45 % alteration). The true logs are kept in `truth/true_log.csv` so the model can be judged against
the truth and not only against the logs (Section 5).

**Defects.** 10 deliberately injected defect types (overlaps, gaps, reversed intervals, duplicate
collars, below-detection strings, sentinel values, a collar elevation outlier, missing surveys, ...),
a biased CRM batch (the whole batch is biased: routine samples as well as the CRMs), four
contaminated blanks and two CRM inserts with the wrong label. Separately, 47 magnetic survey
stations are disturbed by magnetite; 44 of them break the total-field or dip limits and are
detected (ADR-0021).

The true field is used only to **measure** results (model accuracy, estimation error). It is never
an input to modelling or estimation.

## 2. Validation, QA/QC and curation

**Validation** (`pgm validate`) runs one rule per defect type and reports 46 issues (27 errors,
19 warnings) in 122 collars, 28,952 samples and 57,810 original results: for example 6 overlapping intervals, 4 reversed
intervals, 3 intervals beyond the hole depth, 2 duplicate collars, 4 duplicate sample IDs, 6 sentinel
values (-999 style), 12 below-detection strings, 2 holes with no survey. The collar elevation is
checked against the **DTM** (threshold 10 m), not against neighbouring collars: with hundreds of
metres of relief, neighbours are no reference.

**QA/QC acts** (`pgm qaqc`, ADR-0016): the review does not only draw charts.

- CRMs are control-charted against the certified value (warning beyond 2 SD, fail beyond 3 SD, or
  the second of two consecutive warnings on the same side); a **moving-average bias chart** per CRM
  (window 5) shows drift. One batch, B0662, fails (Cu +10.6 %, Au +7.2 % against the certified
  values).
- A **failed batch flags its routine samples**, not only its CRMs: `reassay_requests.csv` lists
  them (52 requests in all, including the neighbours of the contaminated blanks) and
  `batch_impact.csv` states what the failure is worth if the assays are used as reported (B0662:
  40 samples, 80 m in one hole, 0.14 % of the metres, 0.21 % m of copper overstated).
- A **contaminated blank** (above 5x the detection limit; four found) triggers a check of the two
  routine samples either side (`blank_adjacent`).
- Duplicates are assessed by type, each with its own HARD limit (half absolute relative difference,
  90th percentile): field 20 %, coarse reject 10 %, pulp 5 %. Results (Cu, Au): field 12.9 % and
  11.8 %, coarse 6.6 % and 6.9 %, pulp 3.4 % and 3.7 %; all inside their limits.
- A CRM insert whose value matches another CRM's certificate rather than its own label is reported
  as a **mislabel** (two found: S012327 and S029774) and is excluded from its CRM's control chart.
- Control samples never enter the estimation data.
- **The re-assays come back** (ADR-0031). The generator returns a re-assay for each of the 52
  requested samples, in two new batches with their own CRM inserts, and nothing else is re-assayed.
  The value of a sample is chosen by a priority rule: an accepted re-assay beats the original, an
  umpire or duplicate result is never chosen, a quarantined, sentinel or missing result is never
  chosen. On the default run the 40 samples of B0662 (80 m of BH108) carry a value again, 10 % lower
  than the biased original, instead of being quarantined; the 12 samples next to a blank change by
  -0.5 % on average. Every change is listed in `reassay_effect.csv` (`docs/data-quality.md`,
  Section 3). A sample without a re-assay keeps its original, and compositing sees the same values.
- **Umpire check** (spec 005 AC98): about 5 % of the pulps, stratified by Cu grade, are sent to a
  second laboratory. The review pairs them with the originals and reports the mean relative
  difference with its 95 % interval, a reduced major axis regression and HARD percentiles, against
  assumed limits. On the default run the second laboratory reads +1.6 % higher in Cu and 2.1 % lower
  in Au than the routine one, slopes 1.015 and 0.975, HARD p90 3.1 % and 4.3 %: inside the limits.
  The umpire never replaces an original (`docs/data-quality.md`, Section 4).

**Failed-batch policy** (ADR-0016): the default is `quarantine`: the Cu and Au of a failed batch are
held out of the modelling extract until the re-assay returns (the sample and interval remain,
flagged `quarantined`); `include_flagged` keeps the values with a `failed_batch` flag and is a
documented risk decision, not a default.

**Curation** (`pgm curate`, ADR-0015) is a **query register**, not a repair step. It never changes
the length of a sampled interval and never interpolates an assay. The one interpolation is the
azimuth of a magnetically disturbed survey station, taken in depth between the nearest undisturbed
stations with its dip kept, and each one is a query (ADR-0021). Each issue becomes a query with an
owner and a status in `outputs/curation/queries.csv` (103 queries, of which 86 open and 17 closed,
by rule: 44 `interpolate_disturbed_magnetic_azimuth`, 12 `bdl_to_half_dl`, 12 `gap_retained`,
6 `sentinel_to_missing`, 6
`quarantine_overlapping_interval`, 4 `swap_reversed_interval`, 4 `rename_duplicate_sample_id`,
4 `blank_adjacent_reassayed`, 3 `quarantine_interval_beyond_depth`, 2 `drop_duplicate_collar`,
2 `crm_mislabel`, 2 `planned_orientation_low_confidence`, 1 `failed_batch_reassayed`,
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
(Section 7). The lengths of the 13,838 composites used run from 2.0 to 5.5 m (median 4.0 m); 343 are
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
| POR_HYP | 0.59 / 0.58 | 23.1 / 22.7 % | 3.5 / 3.5 % | no | none | 0 | 0 % |
| HALO_PROX | 0.85 / 0.86 | 30.1 / 30.6 % | 5.1 / 5.2 % | no | none | 0 | 0 % |
| HALO_HYP | 0.49 / 0.50 | 20.6 / 20.9 % | 3.2 / 3.1 % | no | none | 0 | 0 % |
| SUPERGENE | 1.19 / 0.79 | 38.6 / 29.8 % | 7.0 / 3.8 % | no | none | 0 | 0 % |
| OXIDE | 0.90 / 0.71 | 30.9 / 27.0 % | 6.0 / 4.4 % | no | none | 0 | 0 % |
| LEACHED | 1.05 / 0.62 | 34.5 / 24.6 % | 7.1 / 3.6 % | no | none | 0 | 0 % |

No domain has an outlier population: the upper tails stay on the main lognormal line, the top
percentile holds 3.1-7.1 % of the metal and the top decile at most 39 %. So no top-cut is
applied. The fixed 99.5th-percentile caps used before removed metal without such evidence; the
composite file still carries them, for display only (TD-016).

## 5. Geological model

`pgm curate`, `pgm model`, `pgm blockmodel` build the model from the curated logs with GemPy
(implicit modelling: stock contact, dyke and weathering surfaces, under the ground surface of the
project DTM) and then a 10 x 10 x 10 m block model carrying lithology, weathering and domain codes
(ADR-0014).

**Ground surface from the DTM (spec 005 AC84, ADR-0028).** The ground surface of the model is the
project DTM, the terrain model curation already checks the collar elevations against (synthetic:
the true ground plus a smooth error of up to 1.2 m, standing in for DEMNAS or lidar). `pgm model`
samples it on a 10 m grid over the model extent (`modelling.model.dtm_spacing_m`) and reads the
grid back by bilinear interpolation; air and rock are split on it and the weathering bases hang
from it. Until spec 005 the ground was a thin-plate spline through the 120 collar elevations,
24.1 m RMSE from the true ground on this ridge-and-valley terrain; from the DTM it is **0.60 m**
(ci-small 0.60 m). The collars now check the ground instead of drawing it: collar RL minus DTM
has a mean of +0.05 m, an RMS of 0.78 m and a largest value of 1.84 m over 120 collars
(`model_report.md`). The price is that the top metre or two of a few holes can now sit above the
modelled ground (12 volcaniclastic composites are predicted as air). `modelling.model.topography:
collars` restores the collar spline for a project without a DTM.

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
0.5 deg, 0.7 m and 0.6 m of the generator's plane: synthetic core marks the fault more clearly
than real core would. When the interpretation fails its checks, the model uses a stated plane
if one is configured, else no fault (ci-small: 16 holes, rejected, no fault).

`pgm model` also rebuilds the model with the fault moved one parameter at a time and reports the
agreement (`outputs/model/fault_sensitivity.md`):

| Variant | Lithology vs logs | vs truth | Accuracy within 50 m of the fault | Host F1 near the fault |
|---|---:|---:|---:|---:|
| Interpreted | 97.27 % | 98.33 % | 99.70 % | 0.998 |
| Dip -10 / +10 deg | 97.13 / 97.05 % | 98.17 / 98.06 % | 98.57 / 98.45 % | 0.987 / 0.987 |
| Position -25 / +25 m | 96.98 / 97.02 % | 97.99 / 98.07 % | 97.82 / 97.95 % | 0.979 / 0.979 |
| Throw -15 / +15 m | 96.75 / 96.87 % | 97.22 / 97.73 % | 98.07 / 97.92 % | 0.981 / 0.980 |
| No fault | 96.17 % | 96.65 % | 96.08 % | 0.958 |

The headline agreement hardly moves (at most 1.1 points), so it cannot tell a good fault from a
plausible wrong one; the accuracy near the fault can (1-2 points for a wrong position or throw,
3.6 without a fault). The stock is not displaced by the fault, so its F1 does not move.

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
| Lithology, all 120 holes (15,451 composites) | 97.27 % | 98.33 % |
| Lithology, 24 held-out holes (every fifth hole removed and refitted) | 96.51 % | 97.53 % |
| Weathering zone, all holes | 97.24 % | 98.13 % |

The composites whose logged code differs from the true one are 1.28 % for lithology and 2.78 % for
weathering. The weaker weathering zones are the thin, patchy ones (against the truth: oxide 83.4 %,
supergene 72.5 %, leached 95.2 %, hypogene 99.4 %). On points sampled within 100 m of the picks the
lithology accuracy against the true geometry is 98.0 %; the stock (porphyry, with its phases and
breccia) has precision 0.75, recall 0.98, **F1 0.85 and IoU 0.74**, so the modelled stock is
still generous, as in Section 8. With the DTM as the ground (above) the topography RMSE is
0.60 m; against the collar spline these checks read 97.35 / 98.41 % (lithology), 96.54 / 97.56 %
(held out) and 97.23 / 98.08 % (weathering), so the ground surface hardly moves them. The ci-small configuration (16 holes) passes the agreement gate too (97.4 % against the
logs, 99.0 % against the truth), although its stock is poorly resolved (F1 0.52).

**Stock gate (spec 004 AC74).** The all-unit agreement is dominated by the host rocks, which fill
most of the volume: it stays near 98 % even when the stock is a third too large. So `pgm model`
also exits 1 when the stock F1 against the true stock falls below `min_stock_f1`, next to the
AC7 agreement gate (unchanged at 90 %). The threshold is 0.80 on the default data: about 6 %
below the measured 0.849, so a regression of the stock geometry fails while the run-to-run
movement of the interpretation does not (0.847 to 0.849 between the resource workstream's run and
the integrated one; the stock is not faulted, so the fault variants leave it at 0.849). It is a
regression gate set from the current result, not a quality target: a stock with precision 0.75
is still a known weakness (TD-007). ci-small (16 holes) resolves the stock outline poorly (F1
0.517, IoU 0.349) and carries its own gate, 0.48, set the same way.

## 6. Estimation domains and exploratory analysis

Estimation domains come from the lithology and weathering codes and, in the hypogene host rock,
from the distance to the modelled stock (`outputs/estimation/eda_report.md`, `halo_report.md`):

| Domain | Meaning | Composites | Holes | Cu mean / declustered (%) | Cu CV | Cu-Au r |
|---|---|---:|---:|---|---:|---:|
| POR_HYP | porphyry stock (with its phases and breccia), hypogene | 1,946 | 40 | 0.329 / 0.311 | 0.59 | 0.65 |
| HALO_PROX | proximal halo: host rock within 90 m of the modelled stock, hypogene | 2,982 | 67 | 0.072 / 0.054 | 0.85 | 0.81 |
| HALO_HYP | distal halo: host rock beyond 90 m, hypogene | 8,065 | 112 | 0.021 / 0.021 | 0.49 | 0.53 |
| SUPERGENE | supergene blanket (thin, patchy) | 86 | 38 | 0.077 / 0.060 | 1.19 | 0.74 |
| OXIDE | oxide zone | 367 | 107 | 0.020 / 0.018 | 0.90 | 0.51 |
| LEACHED | leached cap | 392 | 75 | 0.006 / 0.006 | 1.05 | 0.15 |
| WASTE | barren dyke | 596 | n/a | not estimated | | |

The weathering domains (leached, oxide, supergene) are taken as such wherever they occur, whatever
the underlying lithology; the hypogene zone is split by lithology into the stock and the halo, and
the halo by distance into a proximal and a distal part. A weathering zone overprints the host, so a
leached, oxide or supergene block belongs to that domain whatever its lithology, and the dyke wins
over everything. The four main domains (POR_HYP, HALO_PROX, HALO_HYP, SUPERGENE) carry the
acceptance gate; the thin oxide and leached sheets are reported but not gated. The supergene
blanket is thin and patchy: 86 composites in 38 holes remain once the slivers are excluded
(Section 4), too few for a variogram of its own (Section 7).

**Proximal halo (spec 004 AC70).** The halo grade decays away from the stock, a trend that a
single stationary domain should not carry (TD-006). The halo composites are profiled against the
3D distance from the block that holds them to the nearest block of the modelled stock, in 10 m bins
(`halo_profile.png`). The mean falls from 0.078 % Cu next to the stock (0.13 % at 10-20 m) to a
distal 0.019 %; the proximal halo ends where the bin mean comes within a quarter of that drop of
the distal mean (`estimation.halo.fraction`): **90 m** on the default data. Blocks and composites
are split by the same distance, so the sub-domain is a shell around the modelled stock, derived from
the profile on every run (or set with `estimation.halo.distance_m`).

| Part | Distance (m) | Composites | Mean Cu (%) | CV | Trend (Cu % per 100 m) | First / last bin mean |
|---|---|---:|---:|---:|---:|---:|
| halo, undivided | 0-300 | 9,753 | 0.0371 | 1.14 | -0.027 | 4.4 |
| proximal (HALO_PROX) | 0-90 | 2,982 | 0.0723 | 0.86 | -0.103 | 1.9 |
| distal (HALO_HYP) | 90-300 | 6,771 | 0.0215 | 0.49 | -0.004 | 1.7 |

The split leaves the distal halo nearly stationary: its trend is a sixth of the undivided halo's,
its CV falls from 1.14 to 0.49 and the ratio of its first to its last bin from 4.4 to 1.7. The
proximal shell keeps a gradient, steeper per metre than the undivided halo but over 90 m only (first
to last bin 1.9). The variogram shows the same: on the same data before the split, the undivided
halo Cu variogram reached 333 / 316 / 155 m on the spec-004 run, the decay read as continuity; the
distal halo now reaches 153 / 139 / 110 m (Section 7). The proximal variogram is long within the shell and short
across it, and still carries part of the decay: the trend is reduced, not removed (TD-006).

**Contact analysis and boundaries (AC30, ADR-0009, ADR-0017).** The grade is profiled against the
signed along-hole distance to the contact, in the holes that cross it (8 m bins up to 80 m on each
side; `contact_profile.png` and `halo_contact_profile.png`, Cu in %, Au in g/t, distance in m;
`contact_report.md`, `halo_contact_report.md`). The rule: a hard boundary where the step in grade
at the contact is at least half the contrast between the far-field means of the two domains;
otherwise a soft boundary, with the sharing distance set by how far the gradational zone reaches
(the farthest bin, on the shorter side, whose mean is still closer to the contact mean than to its
own far-field mean); a soft boundary that would share nothing is reported as hard.

- **Stock / proximal halo: hard.** The step at the contact is -0.113 % Cu, 41 % of the far-field
  contrast of -0.275 % Cu, so the step alone would allow a soft boundary; but the stock bin next
  to the contact is already closer to the stock's far mean than to the contact mean, so no bin
  qualifies and each domain is estimated from its own composites. This matches how the generator
  builds the contact (a step of half the inside grade over 6 m, then a gradational halo;
  ADR-0014).
- **Proximal / distal halo: soft.** The step is -0.001 % Cu, 2 % of the far-field contrast of
  -0.067 % Cu: the grade is gradational across the 90 m line, as expected of a split drawn through a
  continuous decay. Composites within 28 m of the boundary are shared by both sides.
- The weathering boundaries stay **hard** (a block is estimated only from composites of its own
  weathering domain), and the dyke is a hard boundary treated as waste (it is neither estimated
  nor does it feed any neighbour).

**Declustering.** The pad drilling is denser in the core than in the halo, so the raw composite mean
overstates the mean grade (for example HALO_PROX Cu 0.072 % raw against 0.054 % declustered).
Cell declustering is implemented in-house: each composite gets a weight inversely proportional to
the number of composites in its cell; to remove the dependence on the grid origin the weights are
averaged over 16 shifted grids; the cell size is chosen from 20-200 m by the minimum declustered
mean rule. The chosen cell is **200 m, the upper limit of the candidate range, in eleven of the
twelve domain and element pairs** (distal halo gold: 150 m): the declustered mean decreases
monotonically with the cell size. This is a known weakness of the minimum-mean rule when the data
are clustered along one direction and the domains are thin shells. The cell-declustered values are
therefore a secondary diagnostic, not the acceptance reference (ADR-0007, Section 8).

**Cu-Au correlation** is high in the proximal halo (0.81) and the supergene blanket (0.74), lower in
the stock (0.65) and the distal halo (0.53), where the realistic nugget (Section 7) adds independent
short-scale scatter to each metal, and falls in the oxide zone (0.51) and the leached cap (0.15),
where the generator makes copper mobile while gold stays (ADR-0014). Cu and Au are estimated
separately, each with its own variogram, so the lower correlation costs nothing here, but a
co-estimation or a Cu-for-Au proxy would be wrong in the leached and oxide zones.

## 7. Variography and kriging

All numbers: `outputs/estimation/variograms/` (one JSON, one PNG per domain and element, and
`variogram_models.csv`), `orientation_test.md` and `kna_report.md`. The decisions are recorded in
ADR-0008 (variography), ADR-0009 (parent block, neighbourhood, contact), ADR-0017 (borrowed
models) and ADR-0022 (orientation tested against the geology).

**Experimental variograms (AC28)** are computed in-house per domain and element (domains with at
least 150 composites) as standardised variograms, `1 - rho(h)`: the correlogram removes the head
and tail mean and variance of each lag, so the sill is 1 by construction (the figures label the
axis "sill 1, no unit"), domains and directions compare on one scale, and a trend or proportional
effect weighs less than in the raw semivariogram. The model is rescaled by the domain variance for
kriging, which runs in original units (Cu %, Au g/t). Lags reach half the domain extent along each
axis (the lag spacing is one eighth of that reach, between 8 m and 20 m). A lag with fewer than 30
pairs, or beyond the first lag that rises above 1.2 (a trend, not spatial correlation), stays on the
figure but is not fitted.

**Nugget (AC27).** The nugget is fixed first, from the **downhole** variogram: pairs along the same
hole at the composite length (4 m), the first three lags extrapolated to zero distance. It is never
set below the measurement error that the field duplicates falling in the domain imply (their
relative error variance, divided by the two samples a composite averages). The nugget is 0.12 to
0.29 of the variance in the stock and the halo, 0.52 for oxide copper and 0.90 for leached copper,
where the generator adds independent scatter to mobile copper (ADR-0014); the fit of the
directional variograms does not move it.

**A realistic nugget (spec 004 AC75).** On the earlier data the relative nugget was 2-6 % of the
sill in the stock and the halo: smoother than porphyry copper assays at 4 m support. The generator
now multiplies each sample grade by a seeded lognormal factor (`grade.nugget_sd` 0.35), at sample
support only, so the true block grades are unchanged and the run stays deterministic. The
target, a relative nugget of about 10-35 % for 4 m Cu composites in the stock and the halo, is a
**stated assumption**: no published range for a comparable deposit was verified. The effect on the
estimate:

| Data | KNA kriging efficiency | KNA slope | Cu RMSE against the truth, OK / NN / IDW | OK below NN |
|---|---:|---:|---|---:|
| spec-003 (nugget 2-6 %) | 0.665 | 0.883 | 0.0369 / 0.0456 / 0.0368 | 19 % |
| realistic nugget only | 0.636 | 0.867 | 0.0377 / 0.0509 / 0.0374 | 26 % |
| spec-004 integrated estimate (nugget, halo split, below-data limit, delivered survey data path) | 0.578 | 0.858 | 0.0454 / 0.0669 / 0.0459 | 32 % |
| spec-005 integrated estimate (DTM ground, re-assays, classification by efficiency; this run) | 0.579 | 0.859 | 0.0454 / 0.0670 / 0.0460 | 32 % |

The efficiency falls as expected of less continuous grade; the last row also tests three domains
(the stock and both halo parts) instead of two, so its fall is not the nugget's alone. Nearest
neighbour, which honours every sample in full, suffers most from the added scatter, so the
advantage of kriging over it grows from 19 % to 32 %. The RMSE of the last row is over fewer and
different blocks (the below-data limit removes the deepest ones), so only the OK-against-NN ratio
compares across the rows.

**Orientation (AC28, spec 004 AC71, ADR-0022).** Variogram fans propose an orientation: a
horizontal fan every 15 degrees gives the azimuth of greatest continuity (mean of the standardised
variogram over the lags up to 100 m), a fan in the vertical plane of that azimuth gives the
plunge, and a fan across the major axis gives the rotation of the semi-major axis. In each main
domain the fan orientation is then **tested against the geological orientation** (N315, flat: the
stock's elongation) by leave-one-hole-out cross-validation of Cu with the estimate's own search,
and kept only if its model passes the acceptance criteria and its RMSE is at least 1 % lower; a
tie goes to the geology. A fan whose score varies by less than 10 % has no clear minimum; one whose
angles within 1 % of its lowest score span 30 degrees or more has a flat bottom, and that angle is
reported as undetermined. Gold uses the copper orientation of its domain.

| Domain | Fan (az / plunge / rot) | RMSE fan / geological | Slope fan / geological | Used |
|---|---|---|---|---|
| POR_HYP | 90 / 60 / 90 | 0.1675 / 0.1663 | 0.829 / 0.838 | geological |
| HALO_PROX | no fan model passed | n/a / 0.0388 | n/a / 0.935 | geological |
| HALO_HYP | 150 / 45 / 75 | 0.0089 / 0.0089 | 0.771 / 0.761 | geological (fan -0.7 %, not 1 % better) |
| SUPERGENE | 120 (flat sheet) | not tested | not tested | borrowed from OXIDE |

The stock's vertical fan is flat from 60 to 90 degrees: **the plunge of the stock's continuity is
undetermined between 60 degrees and vertical**. Its fan contrasts are 11-14 %, clear but weak. In
the geological frame the stock model ranks the axes as the stock does (longest vertically and along
N315, shortest across), and its long structure reaches the bound of its range across the stock and
vertically; ADR-0022 sets out why continuity runs this way.

**Thin sheets (AC28).** The supergene, oxide and leached domains are sheets (median intersected
thickness below 60 m): a vertical range in elevation would only measure the sheet thickness. Their
coordinates are unfolded, `z' = z - base(x, y)`, with the base of the sheet interpolated in plan
(inverse distance squared over the 8 nearest holes) from the bottom of the deepest composite of
each hole, so the vertical axis measures the position in the sheet; the
orientation is flat (a horizontal fan only), and the across-sheet range is bounded by the
90th-percentile thickness. Where the across-sheet variogram does not reach the sill within the
sheet, the structure is zonal: the grade is continuous across the sheet and the model claims no
physical range there. A zonal axis carries a **finite declared cap** of 10,000 m
(`estimation.variography.zonal_range_m`, spec 005 AC94, ADR-0030), shown as `cap` in the table
below and named in `zonal_axes`: at the 300 m search reach a spherical structure with that range
keeps 95.5 % of its covariance (a 4.5 % departure from a true zonal model), 10,000 m is also the
value of the zonal example in the Datamine variogram help, and a package can type it. The cap is
not tested against the range bound.

**Small domains borrow a model (ADR-0017).** A domain with fewer than 150 composites borrows the
model of the fitted domain of the same geometry (sheet or body) drilled by the most holes: the
holes, not the composites down a hole, inform the lateral ranges. The borrower keeps the donor's
shape (relative nugget, ranges, orientation), its nugget and sills are rescaled to its own
variance, and a borrowing sheet is unfolded against its own base. The supergene (86 composites)
borrows the oxide model (107 holes, against 75 for the leached cap). `variogram_models.csv` marks
the acceptance of a borrowed model as the donor's.

**Model and acceptance.** Nugget plus one or two nested spherical structures, with zonal candidates
along any of the three frame axes, fitted by weighted least squares (weights pairs /
model^2, Cressie 1985) over the three principal directions; the simplest model that meets the
acceptance criteria is kept. A fit is accepted when the total sill is in 0.8-1.2, the pair-weighted
mean |model - experimental| is at most 0.10 in every direction, and no fitted range lies within 2 % of
its bound (a zonal axis carries the declared cap and is not tested). If no model passes, the
experimental variograms are recomputed with the next (angle
tolerance, largest lag spacing) pair of a fixed schedule, (22.5 degrees, 20 m), (22.5, 40), (30, 30),
(45, 20), and the first passing fit is kept. Every figure shows the used and the skipped lags,
the model, the nugget, the misfit per direction, the fans, and the acceptance result in its
title. The models that estimate:

| Domain | Element | Fitting frame (az / plunge / rot) | Nugget (std.) | Structures: std. sill (ranges major / semi-major / minor m; major and minor axis trend/plunge) | Worst misfit | Acceptance |
|---|---|---|---:|---|---:|:--:|
| POR_HYP | Cu | 315 / 0 / 0 | 0.207 | 0.63 (84 / 67 / 25; 000/90, 045/00) + 0.21 (cap / 412 / 103; 045/00, 315/00) | 0.081 | fail: range at bound |
| POR_HYP | Au | 315 / 0 / 0 | 0.227 | 0.58 (79 / 75 / 26; 000/90, 045/00) + 0.24 (cap / 227 / 102; 000/90, 315/00) | 0.049 | fail: range at bound |
| HALO_PROX | Cu | 315 / 0 / 0 | 0.122 | 0.51 (135 / 118 / 69; 000/90, 045/00) + 0.43 (487 / 455 / 59; 000/90, 045/00) | 0.049 | fail: range at bound |
| HALO_PROX | Au | 315 / 0 / 0 | 0.125 | 0.62 (427 / 177 / 44; 000/90, 045/00) + 0.29 (200 / 164 / 77; 315/00, 000/90) | 0.084 | pass |
| HALO_HYP | Cu | 315 / 0 / 0 | 0.289 | 0.70 (153 / 139 / 110; 315/00, 045/00) | 0.041 | pass |
| HALO_HYP | Au | 315 / 0 / 0 | 0.268 | 0.75 (179 / 163 / 102; 000/90, 045/00) | 0.069 | pass |
| SUPERGENE | Cu | 120 / 0 / 0 (unfolded) | 0.522 | 0.68 (cap / 395 / 303; 000/90, 210/00) | 0.100 | borrowed (OXIDE) |
| SUPERGENE | Au | 120 / 0 / 0 (unfolded) | 0.126 | 0.54 (cap / cap / 221; 210/00, 120/00) + 0.53 (cap / 493 / 66; 000/90, 210/00) | 0.080 | borrowed (OXIDE) |
| OXIDE | Cu | 120 / 0 / 0 (unfolded) | 0.522 | 0.69 (cap / 395 / 303; 000/90, 210/00) | 0.100 | pass |
| OXIDE | Au | 120 / 0 / 0 (unfolded) | 0.126 | 0.54 (cap / cap / 221; 210/00, 120/00) + 0.52 (cap / 493 / 66; 000/90, 210/00) | 0.080 | pass |
| LEACHED | Cu | 150 / 0 / 0 (unfolded) | 0.897 | 0.25 (cap / 334 / 151; 000/90, 240/00) | 0.036 | pass |
| LEACHED | Au | 150 / 0 / 0 (unfolded) | 0.248 | 0.33 (cap / 63 / 41; 000/90, 150/00) + 0.23 (cap / 325 / 63; 000/90, 240/00) | 0.096 | pass |

`cap`: a zonal axis at the declared 10,000 m. For the unfolded sheets the vertical axis is the
position in the sheet, so a zonal vertical axis is the sheet's major axis. Against the table of
spec 004 (frame order, `inf` for zonal), only the order and the labels change, except for three
fits that moved slightly because a 10 km range replaced an infinite one: the stock Au first
structure 80 / 75 / 27 m became 79 / 75 / 26 m (standardised sills 0.583 / 0.234 became
0.579 / 0.237), the stock Cu sills 0.637 / 0.209 became 0.635 / 0.212 at the same ranges, and the
oxide Au long structure (borrowed by the supergene) 489 m became 493 m, its sill 0.534 became
0.524 and the worst misfit 0.079 became 0.080. The estimate's error against the
truth was unchanged at the reported precision on the workstream run; Section 8 gives the
integrated values.

**Three of the models that estimate fail one criterion**, the range bound: in the stock (Cu and Au)
and in proximal copper, a long structure does not reach the sill within the lags across the stock
or vertically (stock), or along the shell (proximal halo). Their sill and misfit pass. The
cross-validation chose these geological-frame models over a stock fan model that passes every
criterion and cross-validates 0.7 % worse; with search radii clipped at 300 m, how far beyond its
bound a long range really reaches hardly changes the kriging weights. The failure is reported in
the figure titles and `variogram_models.csv`, not waived (ADR-0022).

**Axes, ranges and the package export (spec 005 AC94, ADR-0030).** All structures of a model are
fitted in one frame, the orientation of the test above (axis 1 along the azimuth and plunge, axis
2 the horizontal axis across it turned by the rotation, axis 3 normal to both). Until spec 005 the
table listed each structure's ranges in that frame order under the names major / semi-major /
minor, so the stock's longest ranges (84 m and 412 m, vertical) sat in the "minor" column. Each
structure is now written in its **principal form**: ranges sorted major >= semi-major >= minor,
each axis as trend / plunge (pointing down; a vertical axis reads `000/90`), the azimuth / plunge
/ rotation that puts the major axis on the longest range, and the dip, dip azimuth and pitch of
the plane of the major and semi-major axes (pitch measured from the strike, dip azimuth - 90,
toward down-dip). This is a re-labelling, not a re-fit: a test rebuilds every principal form and
checks it gives the same covariance. `variogram_models.csv` keeps the fitting frame in its
`frame_*` columns.

`variogram_export.csv` and `variogram_export.md` (in `outputs/estimation/variograms/`) write each
model in the fields of a Datamine variogram model file: `VREFNUM`, `VANGLE1-3`, `VAXIS1-3`,
`NUGGET`, and per structure `STn` (1 spherical) and `STnPAR1-4` (ranges along the rotated X, Y
and Z, then the sill). One rotation per model: the axes of the **dominant structure** (largest
sill) become Y (major), X (semi-major) and Z (minor), and every structure's ranges are written
along them. VAXIS is 3, 1, 2: rotate about Z (the azimuth of Y), then about the new X (its
plunge), then about the new Y; each rotation is clockwise when viewed along the positive axis
towards the origin, as the Datamine help states it
([variograms](https://docs.dataminesoftware.com/StudioRM/Latest/STUDIO_RM/Grade%20Estimation%20Variograms.htm),
[rotation convention](https://docs.dataminesoftware.com/StudioRM/2.0/STUDIO_RM/Grade%20Estimation%20Search%20Volume%20Introduction.htm),
both read 2026-12-11). A test rebuilds the axes from the exported angles with an independent
implementation of that convention. Where another structure ranks the same axes differently (the
stock Cu long structure), the row says so (`own_order_differs`); the values are still exact. For
**Leapfrog Edge** the help pages reached (help.seequent.com, Geo 5.1 variograms, Geo 6.0 ellipsoid
widget) name dip, dip azimuth and pitch and major / semi-major / minor ranges but do not define the
pitch reference or sense: the export gives the generic dip / dip azimuth / pitch above and marks it
**unverified for Leapfrog Edge**. No official Isatis documentation was reached: **unverified for
Isatis**. Nothing was typed into a licensed package (TD-031).

**Kriging neighbourhood analysis (AC29, spec 004 AC74).** The parent block, the neighbourhood and
the discretisation are chosen by ordinary kriging of test positions in the stock and both halo
parts (Cu, 500 positions per domain) and four sweeps, each fixing the winner of the previous one:
parent size, largest neighbourhood, smallest neighbourhood, discretisation. Metrics: slope of
regression, kriging efficiency (BV - KV) / BV, the weight simple kriging gives to the mean, and the
sum of the negative weights. Each panel of `kna.png` names its test positions. The parent sweep is
run twice: on well-informed positions (sub-blocks within 30 m of a composite), which decide, and on
typical positions (at the median distance to the nearest composite, 49-157 m by domain), reported
only.

| Parent (m) | Slope, well-informed | KE, well-informed | Slope, typical | KE, typical |
|---|---:|---:|---:|---:|
| 10 x 10 x 10 | 0.867 | 0.561 | 0.607 | 0.120 |
| **20 x 20 x 10** | **0.859** | **0.579** | **0.610** | **0.132** |
| 30 x 30 x 10 | 0.844 | 0.584 | 0.610 | 0.138 |
| 40 x 40 x 10 | 0.823 | 0.578 | 0.597 | 0.131 |
| 50 x 50 x 10 | 0.795 | 0.545 | 0.593 | 0.132 |
| 60 x 60 x 10 | 0.767 | 0.518 | 0.584 | 0.127 |

The rule takes the smallest parent whose efficiency is within 0.005 of the best: **20 x 20 x 10 m**
(efficiency 0.579, within 0.005 of the best, 0.584 at 30 x 30 x 10 m). At typical positions the
efficiency is only 0.12 to 0.14 whatever the parent: away from the holes a 20 m block is poorly
estimated, and the same rule there would choose 30 x 30 x 10 m. The estimate keeps the 20 m parent, because the classification, not the
block size, takes care of the poorly informed blocks: since spec 005 the Indicated test requires a
kriging efficiency of at least 0.30 (half the well-informed 0.579) and a slope of at least 0.60 (the
typical-position slope), Section 9. At most **24** composites (slope 0.859, as with 32; 0.770 with 8).
The smallest neighbourhood is tried only above the four composites allowed per hole, so **at least
two holes inform every block**: **8** composites estimates 972 of the 979 test blocks that the most
permissive minimum (5) estimates, above the 95 % floor. Discretisation **5 x 5 x 2**: the block
variance is within 1 % of the finest candidate (2 x 2 x 1 is 9.1 % off).

**Local ordinary kriging** (`LocalOrdinaryKriging`, own implementation behind the `GradeEstimator`
port):

- Support: each 20 x 20 x 10 m parent cell is estimated once per domain it contains, as the
  average of its 5 x 5 x 2 discretisation points. The 10 m sub-blocks keep the volume: a sub-block
  inherits the estimate of its parent cell **in its own domain**, so a parent cell that straddles a
  contact carries two estimates, each over the right volume (AC29).
- Search: an ellipsoid oriented like the variogram (azimuth, plunge, rotation), radii equal to the
  fitted ranges clipped to 100-300 m; blocks with no composite within 150 m are not estimated;
  8-24 composites, at most 4 per drillhole (`search.min_samples` must exceed `max_per_hole`, so a
  single hole never informs a block alone). Thin sheets are searched in the unfolded frame.
- **No grade below the drilling (spec 004 AC69).** Each sub-block carries `below_data_m`, its
  vertical distance below the deepest composite of its own domain within 150 m horizontally (the
  search reach; zero where a composite of that domain lies at or below it). A block more than
  **45 m** below the data (`estimation.resource.max_below_data_m`), half the nominal 90 m drill
  spacing, is **not estimated**. Between holes the classification accepts interpolation over half
  the spacing; below the deepest hole nothing informs the grade from beneath, and ordinary kriging
  would carry the bottom-of-hole grade downward while the stock grade falls with depth. Capping such
  blocks at Inferred was rejected: it would still put a projected grade into the statement.
  218,591 sub-blocks are left unestimated by this limit; 398,963 carry a Cu estimate.
- The whole estimate step (variography, orientation test, neighbourhood analysis, kriging and
  validation) takes about 5 minutes on a developer laptop.
- Outputs per block: Cu_ok, Au_ok, kriging variance, slope of regression (Vann et al., 2003), number
  of samples and holes, mean distance to the nearest composite, distance below the data, and since
  spec 005 the Cu kriging efficiency (`cu_ke`), the 3D distance from the parent cell to the nearest
  composite (`nearest_m`) and the distance to the nearest composite in the metric of the
  first-structure Cu ellipsoid (`range_ratio`, 1 on its surface). The nugget
  is on the diagonal only; the covariance to the block excludes it. Negative estimates would be set
  to zero and counted: none occurred.
- NN and IDW estimators are run with the same search for validation only. The OK implementation is
  tested against hand-solved systems (two and three samples), exactness at a data point, symmetry,
  weight sum of one and a variance of zero for a point on a datum.

## 8. Validation of the estimate

All numbers: `outputs/estimation/validation_report.md` and `validation.json`.

**Global mean (AC9, first criterion, ADR-0007).** The gate compares the kriged (OK) mean of the
estimated blocks with the **nearest-neighbour (polygonal) declustered mean** of the same blocks, within
5 % per main domain (POR_HYP, HALO_PROX, HALO_HYP, SUPERGENE) and element: the standard global-bias
check of resource estimation. The thin oxide and leached sheets are reported, not gated. The true
mean (read from the synthetic field, only to judge) is shown next to both.

| Domain | Element | OK | NN | OK vs NN | Gate | True | OK vs NN (informed blocks) |
|---|---|---:|---:|---:|:--:|---:|---:|
| POR_HYP | Cu % | 0.315 | 0.329 | -4.4 % | pass | 0.262 | -2.3 % |
| POR_HYP | Au g/t | 0.287 | 0.284 | +1.0 % | pass | 0.238 | +2.6 % |
| HALO_PROX | Cu % | 0.062 | 0.061 | +1.4 % | pass | 0.056 | +1.3 % |
| HALO_PROX | Au g/t | 0.072 | 0.070 | +2.3 % | pass | 0.066 | +2.7 % |
| HALO_HYP | Cu % | 0.020 | 0.020 | -0.2 % | pass | 0.021 | +0.0 % |
| HALO_HYP | Au g/t | 0.031 | 0.031 | -0.6 % | pass | 0.031 | -0.3 % |
| SUPERGENE | Cu % | 0.057 | 0.058 | -1.7 % | pass | 0.040 | -3.7 % |
| SUPERGENE | Au g/t | 0.043 | 0.043 | -0.6 % | pass | 0.039 | -3.7 % |
| OXIDE | Cu % | 0.018 | 0.018 | +1.3 % | not gated | 0.018 | +1.4 % |
| OXIDE | Au g/t | 0.037 | 0.038 | -1.5 % | not gated | 0.040 | -1.1 % |
| LEACHED | Cu % | 0.006 | 0.006 | -4.9 % | not gated | 0.007 | -6.3 % |
| LEACHED | Au g/t | 0.036 | 0.035 | +3.3 % | not gated | 0.038 | +2.3 % |

**Status: met in all four main domains** (within 4.4 %). The supergene blanket, which missed the
gate on the spec-003 data (-6.2 % Cu, -7.2 % Au), passes on the spec-004 data and on this run with
the same borrowed model and search: the realistic nugget changed the samples, and the below-data limit the blocks.
It still rests on 86 composites in 38 holes, so the pass is fragile (TD-017). No pair is beyond 5 %
over all estimated blocks; leached copper, not gated, comes closest (-4.9 %; -6.3 % on the informed
blocks, on a grade of 0.006 % Cu that is mostly nugget). The
**secondary diagnostic** is the cell-declustered composite mean (cell size 200 m, see Section 6):
against it the informed OK blocks differ by -3.8 % (leached Au) to +16.5 % (proximal Cu, where the
200 m cell is wider than the 90 m shell and declusters it against the distal grade). In the stock
both OK and NN are above the true mean (0.315 and 0.329 against 0.262 % Cu): see the stock bias
below.

**Swath plots (AC31)** in X, Y and Z (40 m slices) are in `outputs/estimation/swaths/`, one per
main domain and element plus all-domain Cu and Au. They show **informed blocks only** (Inferred or
better), the OK and NN (declustered) means, the composite mean of each slice and the true field,
with the number of composites per slice as bars, so a slice that departs on two composites reads
as such. A visual check section and plan (composites over blocks, Cu on a log colour scale, mine
grid axes) are `visual_check_section.png` and `visual_check_plan.png`.

**The vertical swath (spec 004 AC69).** In the stock (`swath_por_hyp_cu.png`, right panel) the OK,
NN and composite means and the truth agree from the top of the stock down to about RL 1060 m
(0.42 to 0.31 % Cu). Below it the truth keeps falling, to about 0.26 % at RL 1000 m and 0.18 % at
RL 900 m, while OK stays at 0.27-0.29 % and NN at 0.27-0.30 %; the composites (0.25-0.30 %) stop at
about RL 940 m, and the slices below RL 1000 m hold few of them. Kriging carries the grade of the
deepest intersections down to 45 m below them and sideways into a modelled stock that is wider at
depth than the true one (precision 0.75, TD-007). The below-data limit stops the projection
45 m under the holes, and the intercept-support rule (Section 9, ADR-0026) takes out of the classes
the stock blocks more than 45 m from any stock composite; neither removes the overestimate of the
deepest stock inside that reach. The X and Y swaths
show the same at the stock edges: the truth falls faster than the estimate where the modelled stock
is too wide.

**Error against the true field at block support (AC31, spec 004 AC74).** The generator's 10 m true
grade is averaged over the sub-blocks of each parent cell and domain, the volume that carries one
estimate, and each estimate is compared with that average: like-for-like support, so the RMSE
contains no change of support from point to block (validation only; the truth is never used to
estimate). The stock is reported next to the all-domain headline, which the low-grade halo
dominates.

| Domain | Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |
|---|---|---:|---:|---:|---:|---:|---:|
| ALL | Cu (%) | 0.0454 | 0.0670 | 0.0460 | +0.0047 | +0.0056 | 0.85 |
| ALL | Au (g/t) | 0.0403 | 0.0539 | 0.0406 | +0.0044 | +0.0038 | 0.86 |
| **POR_HYP (stock)** | Cu (%) | 0.1575 | 0.2359 | 0.1596 | +0.0564 | +0.0690 | 0.52 |
| **POR_HYP (stock)** | Au (g/t) | 0.1328 | 0.1784 | 0.1341 | +0.0511 | +0.0453 | 0.63 |
| HALO_PROX | Cu (%) | 0.0358 | 0.0467 | 0.0359 | +0.0052 | +0.0046 | 0.81 |
| HALO_HYP | Cu (%) | 0.0076 | 0.0101 | 0.0077 | -0.0003 | -0.0003 | 0.49 |
| SUPERGENE | Cu (%) | 0.0448 | 0.0548 | 0.0458 | +0.0176 | +0.0183 | 0.74 |
| OXIDE | Cu (%) | 0.0163 | 0.0193 | 0.0163 | -0.0005 | -0.0008 | 0.41 |
| LEACHED | Cu (%) | 0.0132 | 0.0144 | 0.0132 | -0.0021 | -0.0018 | 0.12 |

OK beats NN in every domain and element (32 % lower RMSE for Cu over all domains, a third lower
in the stock): the second AC9 criterion is met. **Stock geometry** (the modelled against the true stock,
Section 5): precision 0.75, recall 0.98, F1 0.85, IoU 0.74. The stock correlation is only 0.52: the
modelled stock is too large, so stock blocks include host rock, and the late low-grade phase and
the breccia are logged and estimated as stock but are not modelled (ADR-0014), so the stock domain
mixes grade populations. The distal halo correlation (0.49) is low because its grade varies little
around its mean: most of its remaining variance is the nugget.

**IDW matches OK on this error** (Cu 0.0460 against 0.0454 over all domains, +1.2 %; 0.1596
against 0.1575 in the stock). OK is kept because it also gives what IDW cannot: a kriging variance,
the slope of regression and the kriging efficiency per block, which drive the classification
(Section 9), and weights that account for the clustering and redundancy of the composites. IDW is a
check, not the estimator.

**By class (spec 004 AC69, spec 005 AC95).** The same comparison per resource class shows where
the error sits, for the classes of ADR-0030 (Section 9) and, in brackets, for the earlier spacing
rule on the spec-004 run (parent cells, OK against the truth averaged over each cell):

| Scope | Class | Parent cells | True Cu mean (%) | OK bias | OK bias (relative) | OK r |
|---|---|---:|---:|---:|---:|---:|
| All domains | Indicated | 51,363 (44,256) | 0.049 (0.064) | +0.0012 (+0.0015) | +3 % (+2 %) | 0.91 (0.91) |
| All domains | Inferred | 51,598 (63,869) | 0.036 (0.023) | +0.0015 (+0.0013) | +4 % (+6 %) | 0.89 (0.81) |
| Stock (POR_HYP) | Indicated | 2,931 (4,782) | 0.327 (0.314) | +0.0073 (+0.0089) | +2 % (+3 %) | 0.68 (0.64) |
| Stock (POR_HYP) | Inferred | 2,957 (548) | 0.292 (0.223) | +0.0200 (+0.0730) | +7 % (+33 %) | 0.56 (0.65) |

Gold follows: all domains Indicated +2.2 % and Inferred +4.8 % (+2.7 % and +4.1 % on the spec-004
run); stock Indicated +2.8 % and Inferred +9.8 % (+4.5 % and +35.7 %). **The Inferred stock bias falls
from +33 % to +7 % (Cu).** Under the spacing rule the Inferred stock was the deepest stock beyond
the drilled intercepts, 548 parent cells overestimated by a third; under the new rule it is mostly
stock between the holes whose kriging efficiency is low, 2,957 cells overestimated by 7 %. Its
correlation is lower (0.56), as expected of blocks the variogram says are poorly estimated. The
thresholds were set before the truth was read (Section 9, ADR-0030); this table only measures them.
Earlier history: before the intercept-support rule (ADR-0026) the Inferred stock was overestimated
by +57 %, and 31 % of its sub-blocks lay outside the true stock (measured afterwards, never used as
an input); the remaining deep-stock bias sits where the grade falls with depth and the stock is
still too wide (TD-023, TD-007).

**Leave-one-hole-out cross-validation (AC31).** Each hole is removed in turn and its composites are
re-estimated by OK at point support from the other holes of the domain, with the same model and
search. The slope is the regression of the composite grade on its estimate (1 = no conditional bias).

| Domain | Element | Composites | Mean error | RMSE | r | Slope |
|---|---|---:|---:|---:|---:|---:|
| POR_HYP | Cu (%) | 1,946 | -0.0077 | 0.1663 | 0.52 | 0.84 |
| POR_HYP | Au (g/t) | 1,946 | +0.0011 | 0.1513 | 0.58 | 0.91 |
| HALO_PROX | Cu (%) | 2,982 | +0.0052 | 0.0388 | 0.79 | 0.93 |
| HALO_PROX | Au (g/t) | 2,982 | +0.0038 | 0.0455 | 0.77 | 0.96 |
| HALO_HYP | Cu (%) | 7,504 | +0.0002 | 0.0089 | 0.52 | 0.76 |
| HALO_HYP | Au (g/t) | 7,556 | +0.0001 | 0.0137 | 0.51 | 0.74 |
| SUPERGENE | Cu (%) | 86 | -0.0027 | 0.0562 | 0.82 | 1.36 |
| SUPERGENE | Au (g/t) | 86 | -0.0005 | 0.0382 | 0.33 | 0.49 |
| OXIDE | Cu (%) | 367 | +0.0000 | 0.0142 | 0.62 | 0.96 |
| OXIDE | Au (g/t) | 367 | +0.0001 | 0.0204 | 0.77 | 0.97 |
| LEACHED | Cu (%) | 391 | +0.0003 | 0.0061 | 0.31 | 0.79 |
| LEACHED | Au (g/t) | 391 | -0.0003 | 0.0154 | 0.78 | 0.99 |

The mean errors are small. The slopes are 0.84-0.96 in the stock and the proximal halo and
0.74-0.76 in the distal halo, where the realistic nugget makes high estimates too high (a
conditional bias that a larger neighbourhood would not remove). They run from 0.49 (supergene Au,
86 composites and a borrowed model) to 1.36 (supergene Cu). A composite whose hole leaves too few
neighbours is not re-estimated, so the distal halo counts fewer composites than it holds.

**Stock bias.** In the stock the OK mean is 0.315 % Cu against a true 0.262 % (+20 %; block-support
bias +0.056 % Cu, NN +0.069). The cause is the geological model and the depth, not the kriging: the
modelled stock is too generous (precision 0.75), so blocks are assigned to the stock, the richest
domain, where the truth is host rock with a lower grade; the late low-grade phase is estimated as
stock; and the deepest stock is estimated from intersections richer than the rock below them. The
contact is hard on this data (Section 6), so no sample sharing changes it; estimation cannot repair
stock volume far from any contact (TD-007, TD-011, TD-023).

## 9. Classification and resource report (AC10)

Classification is illustrative. Since spec 005 (AC95, ADR-0030) it reads what the variogram and
the kriging say about each block, on Cu at the support of the estimate: the number of holes in the
neighbourhood, the distance from the parent cell to its nearest composite (in metres, and in the
metric of the domain's first-structure Cu variogram ellipsoid), the kriging efficiency
(BV - KV) / BV and the slope of regression.

| Class | Rule (all must hold) | Why this value (variogram and KNA, not the truth) |
|---|---|---|
| Inferred | at least 2 holes; nearest composite within **90 m** (3D) | one nominal drill spacing; beyond the longest stock first-structure range (84 m) only the long structure links a block to the data |
| Indicated | Inferred, and the nearest composite **inside the first-structure Cu ellipsoid** of the domain (reduced distance <= 1) | the structure that carries most of the short-scale continuity; a single-structure model takes 2/3 of its ranges, where a spherical structure has reached about 85 % of its sill; a zonal axis keeps its cap |
| | Cu kriging efficiency **>= 0.30** | half the KNA efficiency of a well-informed 20 x 20 x 10 m parent (0.579 / 2 = 0.29, Section 7) |
| | Cu slope of regression **>= 0.60** | the KNA slope at typical positions between the holes (0.610, Section 7) |
| Unclassified | everything else; not reported | |
| Measured | not assigned: about 90 m pads, no grade-control drilling, no reconciliation | |

The rule was written and its thresholds set before the truth was read; the true field only
measures the bias of each class afterwards (Section 8). The earlier rule (three holes within 70 m
on average and a slope of 0.5) used neither the variogram nor the efficiency. The estimate writes
`cu_ke`, `nearest_m` and `range_ratio` per block, and the resource report gives the mean
efficiency and nearest distance per class.

**What the rule changes (integrated default run, 2026-12-11).** Over every estimated block (no
cut-off, no shell) the classes hold 466 Mt Indicated, 469 Mt Inferred and 122 Mt Unclassified,
against 405, 624 and 37 Mt under the spacing rule on the spec-004 run. The stock moves most: 32 % of its estimated tonnes are
Indicated, 33 % Inferred and 36 % Unclassified (59 %, 4 % and 37 % under the spacing rule; most of the
Unclassified stock is the ADR-0026 support rule). Stock blocks fail the efficiency test even near
a hole: the stock carries the shortest continuity (first structure 84 / 67 / 25 m, 25 m across
the stock) and a nugget of 0.21, so between 90 m holes its kriging efficiency is low. The halo,
estimated with longer ranges, gains Indicated tonnes. In the statement (below) Indicated is 91 % of
the tonnes (about 98 % under the spacing rule on the spec-004 run).

The block-by-block classes are then **smoothed into contiguous volumes** (AC33): a majority filter,
bench by bench, over a window that reaches the width of a parent cell on each side (5 x 5
sub-blocks with the 20 m parent of the default data), two passes; a tie keeps the block's own class and unestimated blocks do not vote. Isolated
blocks of another class inside a volume disappear. A block more than 45 m below the data is not
estimated (Section 7), so it is never classified.

A block within 70 m (`low_confidence_radius_m`) of a hole whose orientation is only the planned one
(`survey_confidence = LOW`, Section 2) is capped at Inferred, whatever the rules above give: the
position of such a hole is not measured.

**A stock block needs a stock intercept nearby (ADR-0026).** A block of the stock (`POR_HYP`,
`estimation.resource.support_domains`) with no composite of its own domain within **45 m** in 3D
(`support_max_distance_m`, half the 90 m nominal drill spacing, the same limit as below the data)
keeps its grade but carries **no class**. There the modelled stock outline runs beyond what any
hole has shown to be stock, and the block would take the stock grade into ground that may be host
rock. The cap is applied before and after the smoothing, so no majority vote lifts such a block;
9,275 estimated sub-blocks are left unclassified by it on the default data. The rule uses only the
drilling. It was chosen after measuring three candidates against the truth (one drill spacing,
90 m: stock Inferred bias +48 %; at least three holes: +56 %; half the spacing: the rule kept),
in that order, with no other distance tried; ADR-0026 records the order and why half the spacing
was taken.

**Density (ADR-0017).** Tonnage is block volume x dry bulk density. Each Archimedes measurement
of the curated density table takes the estimation domain of the logged interval at its midpoint; a
domain with at least 30 measurements (`estimation.resource.density_min_measurements`) uses their
mean, a domain with fewer keeps its assumed density, and the report says which applies. Core from
the porous leached and oxide zones is wax-coated before weighing, whatever its density: the
coating follows the weathering state of the core, not the measured value it would bias.

| Estimation domain | Measurements | Mean (t/m3) | Used | Assumed value it replaces (t/m3) |
|---|---:|---:|---|---|
| POR_HYP | 781 | 2.74 | measured | 2.65 (porphyry) |
| HALO_HYP (and HALO_PROX) | 4,392 | 2.72 | measured | 2.7 / 2.6 (andesite / volcaniclastics) |
| SUPERGENE | 37 | 2.57 | measured | 2.5 |
| OXIDE | 129 | 2.26 | measured | 2.4 |
| LEACHED | 149 | 2.05 | measured | 2.3 |
| WASTE | 198 | 2.69 | measured | 2.7 (dyke) |

The proximal halo takes the density of the halo: density is a property of the rock, and the
proximal halo is a grade sub-domain of the same rock. Every domain has enough measurements, so
every tonnage uses measured density. The weathered domains are much lighter than the assumed values
(leached 2.05 against 2.3 t/m3), and the hypogene rock slightly heavier. The dyke is waste and does
not enter the statement.

**Metallurgy from sequential copper (spec 004 AC72).** Sequential copper (CuT, acid-soluble CuAS,
cyanide-soluble CuCN) splits the copper of a sample into oxide (CuAS), secondary-sulphide (CuCN)
and residual primary-sulphide copper. The ratios CuAS/CuT and CuCN/CuT are **interpolated** to the
blocks of each weathered domain by inverse distance (2 to 8 samples within 100 m), and blocks beyond
that take the **domain mean**. A block is oxide copper when half or more of its copper is
acid-soluble, secondary sulphide when cyanide-soluble copper exceeds the residual, primary
sulphide otherwise. Its copper recovery weights each species by an illustrative flotation recovery:
residual copper 88 %, cyanide-soluble 80 %, acid-soluble 0 %; gold 70 % in primary and 60 % in
secondary sulphide blocks. Oxide copper and the leached cap get no flotation recovery.

| Domain | Source of the ratios | Samples | CuAS/CuT | CuCN/CuT | Cu recovery | Au recovery |
|---|---|---:|---:|---:|---:|---:|
| POR_HYP, HALO_PROX | none: hypogene is not assayed, assumed primary sulphide | 0 | 0.00 | 0.00 | 88 % | 70 % |
| HALO_HYP | 5 samples at the base of the blanket, fewer than 20: assumed primary sulphide | 5 | 0.00 | 0.00 | 88 % | 70 % |
| SUPERGENE | interpolated; domain mean beyond 100 m | 67 | 0.08 | 0.61 | 76 % | 60 % |
| OXIDE | interpolated; domain mean beyond 100 m | 66 | 0.62 | 0.09 | 4 % | 5 % |
| LEACHED | not processed: copper depleted | 0 | n/a | n/a | 0 % | 0 % |

(Tonnage-weighted means over the classified blocks.) A hypogene domain with fewer than 20
sequential-copper samples (`min_domain_samples`) is assumed primary sulphide: five samples logged
at the base of the blanket would otherwise set the recovery of the whole distal halo. The
recoveries are **illustrative round numbers, not test work**, and the primary-sulphide assumption
for the hypogene rests on no assay.

**Reasonable prospects (RPEEE, AC32, ADR-0010).** The statement is limited to an illustrative
ultimate pit shell: the Lerchs-Grossmann-equivalent maximum closure of the block values, solved as a
minimum cut with `scipy.sparse.csgraph.maximum_flow` on 30 x 30 x 10 m cells with 45 degree
precedence. Block value: the NSR of ore minus mining cost, or minus mining cost for waste. The NSR
of a block uses its own recoveries from sequential copper.

**Illustrative economics (assumed round numbers, not a study):** Cu US$9,000/t, Au US$2,300/oz,
payable 90 % after treatment, refining and freight; mining US$2/t, processing US$8/t, G&A US$1/t;
overall slope 45 degrees. The cut-off is on **NSR**, US$9/t (processing + G&A, a marginal cut-off);
oxide copper and the leached cap carry no NSR and are not reported (a heap-leach route would need
its own test work). CuEq is reported per metallurgical class with the recoveries of that class.
Unclassified material is waste to the shell.

Statement (`outputs/estimation/resource_report.md`, `resource_statement.csv`), inside the shell
constrained by the permit, protection forest, river buffer and neighbouring IUP (below) and above
the NSR cut-off, rounded to two significant figures (tonnes, NSR, metal) and two decimals
(grades) with the shared `significant` helper:

| Metallurgical class | Class | Tonnes (Mt) | Cu (%) | Au (g/t) | CuEq (%) | NSR (US$/t) | Cu (kt) | Au (koz) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| primary sulphide | Indicated | 27 | 0.21 | 0.22 | 0.35 | 25 | 57 | 190 |
| primary sulphide | Inferred | 2.8 | 0.36 | 0.33 | 0.57 | 41 | 9.9 | 30 |
| primary sulphide | Total | 30 | 0.22 | 0.23 | 0.37 | 27 | 67 | 220 |
| secondary sulphide | Indicated | 0.79 | 0.16 | 0.10 | 0.23 | 13 | 1.3 | 2.5 |
| secondary sulphide | Total | 0.79 | 0.16 | 0.10 | 0.23 | 13 | 1.3 | 2.5 |
| All | Indicated | 28 | 0.21 | 0.22 | 0.35 | 25 | 59 | 200 |
| All | Inferred | 2.8 | 0.36 | 0.33 | 0.57 | 41 | 9.9 | 30 |
| All | Total | 31 | 0.22 | 0.23 | 0.37 | 26 | 68 | 230 |

The constrained shell holds about 150 Mt in the ground (15,373 cells), of which 31 Mt is reported
(strip ratio 3.9); its undiscounted value is about US$230 M under the illustrative economics. The
unconstrained shell of ADR-0010 would report 59 Mt at 0.25 % Cu and 0.25 g/t Au (146 kt Cu,
470 koz Au) from 340 Mt in the ground (strip ratio 4.7, US$510 M); on the spec-004 run (collar-spline
ground, spacing-rule classes, batch B0662 quarantined) it reported 57 Mt (140 kt Cu, 450 koz Au)
from 330 Mt. Before the
intercept-support rule the resource workstream's run reported about 80 Mt, 9.2 Mt of it Inferred,
mostly stock carried beyond the drilled intercepts: the shell and the statement shrink because
unclassified material is waste to the shell. The NSR cut-off of
US$9/t reaches lower-grade hypogene material than a 0.2 % Cu cut-off would, so the reported grade
is lower than in the unconstrained table below. The secondary-sulphide blanket, thin and patchy,
contributes 0.79 Mt of the 31 Mt, all of it Indicated.

**Constrained by the permit and the land status (spec 005 AC85-AC86, ADR-0027).** A shell that
crosses another holder's permit or a protection forest has no reasonable prospects, whatever its
value. The shell therefore may not take a pit cell of rock under four surface constraints, applied
in this order: outside the permit; protection forest, where open-pit mining is prohibited (status
`OPEN_PIT_PROHIBITED`, UU 41/1999 Pasal 38(4), ADR-0020); the river buffer (the spatial plan's
river margin, in the style of a sempadan sungai; its 90 m width is illustrative, not taken from a
regulation); the neighbouring IUP. Every layer is synthetic and fictional. Each polygon is brought
into the mine grid and rasterised on the 30 x 30 m plan columns of the pit grid: a column that
overlaps a no-go zone, or leaves the permit, by more than 0.01 m2 is forbidden whole, every cell of
rock in it takes a value of minus twice the sum of all positive cell values (minus one), and the
maximum closure leaves it out together with every cell whose 45 degree precedence needs it. Land
parcels and the limited production forest whose PPKH is not yet held are not constraints: a
parcel can be acquired and a PPKH applied for (an assumption, not a legal opinion).

| Shell | Plan columns | In-ground (Mt) | Reported (Mt) | Strip ratio | Cu (kt) | Au (koz) | Value (US$ M) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Unconstrained (ADR-0010) | 817 | 340 | 59 | 4.7 | 150 | 470 | 510 |
| River buffer only | 502 | 150 | 31 | 3.9 | 68 | 230 | 230 |
| Permit, protection forest or neighbouring IUP only | 817 | 340 | 59 | 4.7 | 150 | 470 | 510 |
| Constrained (all four) | 502 | 150 | 31 | 3.9 | 68 | 230 | 230 |

Tonnes and metal lost to each constraint, alone (against the unconstrained shell) and
cumulatively in the stated order (against the shell with the constraints before it, so the rows
add up to the total); forbidden columns are plan columns of rock under the constraint
(`pit_constraint_losses.csv`):

| Order | Constraint | Forbidden columns | Lost alone: in-ground / reported (Mt) | Cu (kt) | Au (koz) | Value (US$ M) | Lost cumulatively: reported (Mt) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | Outside the permit | 1 | 0 / 0 | 0 | 0 | 0 | 0 |
| 2 | Protection forest | 0 | 0 / 0 | 0 | 0 | 0 | 0 |
| 3 | River buffer | 187 | 190 / 28 | 78 | 240 | 280 | 28 |
| 4 | Neighbouring IUP | 0 | 0 / 0 | 0 | 0 | 0 | 0 |
| | All four | | 190 / 28 | 78 | 240 | 280 | 28 |

Only the river buffer binds. Its band crosses the unconstrained shell (6.6 ha of the shell's 73 ha
footprint lie in it, `bm_pit_shell_pl`), and the shell cannot be widened across it to reach the
deeper stock: the floor rises from elevation -20 m (RL 980 m) to 60 m (RL 1060 m), and 48 % of
the reported tonnes and 53 % of the contained copper are lost. The protection forest and
the neighbouring IUP lie outside the block model, so they cannot bite on a shell bounded by it;
the permit boundary forbids one column of rock the shell never reached. The cumulative order
changes nothing here; it would matter if two constraints overlapped. The column test is
conservative: on 30 m columns the 90 m band forbids 187 columns of rock (about 17 ha). This is a
screening of where the land status bites, not mine planning: no setback, ramp, haul road, waste
dump or river diversion is designed, and whether the river could be diverted or a constraint
lifted is not assessed (TD-027). ci-small loses 8.5 Mt of its 38 Mt to the same band.

The shells reach the GIS: `bm_pit_shell_pl` holds both footprints with their geodesic overlap with
each constraint layer, `bm_pit_floor_pl3d` the stepped floor, the A3 permit sheet outlines both, and
the PostGIS function `pit_shell_overlap` recomputes the overlaps (the constrained shell measures
0 ha against every layer).

**Grade-tonnage on the statement basis.** `grade_tonnage_nsr.png` (and `grade_tonnage_nsr.csv`)
plots tonnes and mean Cu, Au and CuEq above an NSR cut-off from US$0 to US$40/t, over the
classified blocks inside the shell with the recovery of each block, the basis of the statement; the
dashed line is the statement cut-off. At US$9/t it gives the statement (31 Mt at 0.22 % Cu, 0.37 %
CuEq); at US$20/t, 17 Mt at 0.31 % Cu and 0.51 % CuEq. The Cu cut-off curve
(`grade_tonnage_curve.png`) is the unconstrained sensitivity below.

**By elevation band (spec 004 AC69).** The statement split into 100 m elevation bands
(`estimation.resource.depth_band_m`), with the mean distance below the data:

| Elevation band | Class | Tonnes (Mt) | Cu (%) | Au (g/t) | NSR (US$/t) | Mean distance below data (m) |
|---|---|---:|---:|---:|---:|---:|
| RL 1400-1500 | Indicated | 0.86 | 0.15 | 0.11 | 14 | 0.0 |
| RL 1300-1400 | Indicated | 10 | 0.16 | 0.19 | 20 | 0.0 |
| RL 1300-1400 | Inferred | 0.32 | 0.39 | 0.37 | 45 | 0.0 |
| RL 1200-1300 | Indicated | 11 | 0.23 | 0.24 | 28 | 0.0 |
| RL 1200-1300 | Inferred | 1.2 | 0.36 | 0.36 | 42 | 0.0 |
| RL 1100-1200 | Indicated | 5.2 | 0.25 | 0.24 | 29 | 0.0 |
| RL 1100-1200 | Inferred | 1.2 | 0.34 | 0.30 | 39 | 0.0 |
| RL 1000-1100 | Indicated | 0.13 | 0.27 | 0.25 | 31 | 0.0 |
| RL 1000-1100 | Inferred | 0.11 | 0.36 | 0.31 | 40 | 0.0 |

The constrained shell is shallower than the unconstrained one, so the deep, richer stock below RL
1100 m, which held 7 Mt at 0.35 % Cu in the unconstrained statement of the spec-004 run, is almost
all outside it: 0.24 Mt of the statement lies below RL 1100 m.

**Inferred and Indicated.** Inferred is 2.8 Mt at 0.36 % Cu against 28 Mt at 0.21 % for
Indicated: all of its tonnes lie in the stock (35 % for Indicated), at a mean RL of 1208 m
(1275 m), with the nearest composite 28 m away (23 m) but a mean Cu kriging efficiency of 0.13
(0.60), and no block below the data. **Inferred grades above Indicated in every elevation band,
for a reason the rule makes explicit:** Inferred is stock only, and the stock carries both the
grade and the shortest continuity (first structure 84 / 67 / 25 m, nugget 0.21), so its blocks
between the holes fail the efficiency test at about the same distance from a composite as the
Indicated blocks; Indicated is mostly the well-estimated, lower-grade halo near the stock, with
longer ranges, plus the best-informed part of the stock, which dilutes its grade. Against the truth the Inferred stock is
overestimated by 7 % (33 % under the spacing rule, Section 8): its grade is less certain, not
biased the way the deep Inferred stock was. It is still the less certain number in the statement
and would need infill drilling across the stock (closer than the 25 m first-structure range across
it) before any use.

**Unconstrained sensitivity** (every classified block, without the shell or the NSR cut-off; a
sensitivity, not the statement):

| Cu cut-off | Tonnes (Mt) | Cu (%) | Au (g/t) | Contained Cu (kt) | Contained Au (koz) |
|---:|---:|---:|---:|---:|---:|
| 0.2 % | 43.7 | 0.35 | 0.33 | 151 | 458 |
| 0.3 % | 23.3 | 0.43 | 0.40 | 100 | 299 |
| 0.4 % | 12.2 | 0.51 | 0.45 | 61.9 | 178 |

At 0.2 % Cu the Indicated part is 23.3 Mt at 0.35 % Cu and 0.35 g/t Au (40.4 Mt under the spacing
rule on the spec-004 run); the stock holds 40.8 Mt (Indicated + Inferred) at 0.35 % Cu. The comparison with the 422 USGS
porphyry deposits of OFR 2008-1155 (tonnage against Cu grade, public data from `data/external/`) is
in `grade_tonnage_vs_ofr.png`: the synthetic deposit falls inside the cloud of real porphyry
deposits, which only shows that its size and grade are plausible.

Report disclaimer, repeated at the top of the report: synthetic and fictional, illustrative only,
not JORC 2012 / KCMI 2017 compliant, no Competent Person.

## 10. Limitations

- **Synthetic data.** The generator knows the answer; real deposits have structure the generator does
  not. Good agreement with the truth shows the workflow works, not that a real deposit would behave the
  same.
- **The mean gate checks the estimator, not the geology.** It compares OK with the NN mean; both inherit
  the domain model, so the stock passes the gate while sitting 20 % above the true mean.
  Cell declustering is sensitive to the clustering direction and to thin domains and is kept only as a
  diagnostic (ADR-0007).
- **The Inferred stock is the less certain number** (+7 % against the truth, Indicated +2 %;
  Section 8). Since ADR-0030 it is stock between the holes with a low kriging efficiency
  (0.13 in the statement) and grades above Indicated (0.36 against 0.21 % Cu). Under the spacing
  rule it was the deepest stock, +33 % (+57 % before ADR-0026). The stock as a whole is still
  overestimated (OK 0.315 against a true 0.262 % Cu, TD-007), and the below-data limit stops the
  projection 45 m under the holes but not the bias within that reach (TD-023).
- **The supergene passes the mean gate on fragile ground** (Section 8, TD-017): 86 composites in
  38 holes and a borrowed model; it missed on the spec-003 data.
- **Part of the halo continuity is still a trend.** The proximal split leaves the distal halo nearly
  stationary, but the 90 m proximal shell keeps a gradient and one orientation per domain cannot
  follow a shell that wraps around the stock (TD-006, TD-022). A trend model (universal kriging or a
  distance-to-stock covariate) or locally varying anisotropy would be the next step.
- **Three estimating variogram models fail the range-bound criterion** (stock Cu and Au, proximal
  Cu): their long structure is longer than the lags can resolve. Cross-validation chose them, and
  the failure is reported (Section 7, ADR-0022). The stock plunge is undetermined between 60 degrees
  and vertical.
- **Two contacts are profiled.** The stock / proximal contact is hard and the proximal / distal one
  soft on the evidence of their grade profiles; the weathering boundaries and the dyke stay hard by
  assumption (process boundaries and a barren post-mineral dyke), without a profile of their own.
- **Domain error propagates.** The stock is over-modelled (precision 0.75) and its grade is biased
  high where the model puts stock in place of host rock. The late phase `PO2` and the breccia `BRX`
  are estimated as stock, and the fault is handled by unfaulting the picks, not as a fault object
  (TD-011); its plane is interpreted from the logs (ADR-0024).
- **Metallurgy is assumed.** The hypogene is assumed primary sulphide without a sequential-copper
  assay, and every recovery is an illustrative round number, not test work (Section 9).
- **Slivers are excluded.** 994 composites shorter than 2 m, mostly logging errors near contacts,
  are not used; a real unit thinner than 2 m would be lost the same way.
- **A parent estimate covers the whole parent cell.** Sub-blocks fix the volume at a contact, not the
  grade: a sub-block at the edge of its domain carries the estimate of the whole parent cell, kriged
  from that domain's composites. No change-of-support correction to a selective mining unit is applied; the
  grade-tonnage curve is a curve of estimated blocks. At typical distances from the holes the 20 m
  parent is poorly estimated (kriging efficiency about 0.13, Section 7); the classification, not the block
  size, carries that.
- **The pit shell is a test of reasonable prospects, not mine planning.** One shell, illustrative
  economics, an overall 45 degree slope, no discounting, no nested shells, no schedule, and no
  dilution or ore loss. The land-status constraints (ADR-0027) are screened on whole 30 m columns,
  without setbacks, ramps, haul roads, waste dumps or a river diversion, and the shell cannot
  leave the block-model extent, so constraints outside it are never tested.
- **Classification is illustrative.** It uses the hole count, the distance to the nearest
  composite against the first-structure Cu variogram ellipsoid, the kriging efficiency and the
  slope of regression (ADR-0030), smoothed into contiguous volumes and capped at Inferred near the
  two holes without a survey; the thresholds are judgement anchored on the KNA (TD-032), and there
  is no geological continuity assessment, no QA/QC confidence and no metallurgical test work, so it
  is not a reporting-code classification. The density threshold (30 measurements per domain) is a
  judgement.
- **The variogram export is checked against documentation only** (TD-031): the Datamine fields and
  rotation convention were verified from its help; Leapfrog Edge (pitch reference) and Isatis are
  described generically and marked unverified; nothing was typed into a licensed package.
- **AC5**: no published numeric desurvey example was verified (Section 3).
