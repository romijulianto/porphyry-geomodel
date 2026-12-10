# Methodology

Audience: a geologist or resource-estimation practitioner who wants to know what was done to the
data, why, and how far the numbers can be trusted. Everything here is **synthetic and fictional**
(the Bukit Hijau porphyry Cu-Au deposit; the location is not real). The workflow is real; the
numbers are illustrative only and are **not** a JORC Code (2012) or KCMI Code (2017) estimate: no
Competent Person has reviewed them.

Reproduce everything with `pgm all --config configs/default.yaml` (the estimation step alone takes
about 6 minutes). `configs/ci-small.yaml` runs the same chain on a small deposit
in seconds. Numbers below come from the default configuration, seed 20261210.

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

**Capping** is applied per estimation domain at the 99.5th percentile of the composites of that
domain, separately for Cu and Au (the shared `cap_composites` routine is reused; the composites are
re-labelled by estimation domain first). The caps per domain are in `outputs/estimation/eda_report.md`
(for example Cu 0.98 % in POR_HYP, 1.39 % in SUPERGENE). Capping removes the influence of a few
extreme composites on the variogram and on the local estimates; it is a documented choice, not a
way to make the numbers fit.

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
Domain boundaries are **hard**: a block is estimated only from composites of its own domain. The
dyke is a hard boundary and is treated as waste (it is neither estimated nor does it feed any
neighbour).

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

**Experimental variograms** (`gstools.vario_estimate`) are computed per domain and element
(domains with at least 150 composites) in three directions:

| Direction | Definition | Lag | Lags | Tolerance |
|---|---|---:|---:|---|
| Major | horizontal, N315 (the stock elongation) | 20 m | 15 | angle 22.5 degrees, bandwidth 60 m |
| Semi-major | horizontal, N45 | 20 m | 15 | same |
| Minor / vertical | vertical | 8 m | 30 | same |

No transform is applied: the variograms are fitted and the estimation is carried out in original
units (Cu %, Au g/t). **Model**: nugget plus one or two spherical structures with the three ranges
of the principal axes (rotation: the major axis azimuth, N315, is fixed from the geology; the model
is not rotated further), fitted by a joint weighted least squares over the three directions with
weights N/gamma^2 (N pairs per bin); one or two structures are chosen by AIC, and the total sill is
limited to 1.2 times the sample variance. Ranges are bounded to 10-500 m. Where a direction has too few
pairs (some thin domains vertically) its range is tied to the previous axis and flagged in the JSON.

Fitted models (`outputs/estimation/variograms/*.json`, one PNG per element and domain):

| Domain | Element | Nugget | Sill (struct.) | Range major / semi-major / vertical (m) |
|---|---|---:|---:|---|
| POR_HYP | Cu | 0.0003 | 0.0210 + 0.0132 | 71 / 16 / 125 and 61 / 500 / 380 |
| POR_HYP | Au | 0.0135 | 0.0160 | 75 / 241 / 500 |
| HALO_HYP | Cu | 0.0000 | 0.0025 | 317 / 190 / 500 |
| HALO_HYP | Au | 0.0000 | 0.0033 | 293 / 207 / 500 |
| SUPERGENE | Cu | 0.0000 | 0.0059 | 235 / 71 / 71 |
| SUPERGENE | Au | 0.0007 | 0.0018 | 300 / 74 / 74 |
| OXIDE | Cu | 0.0003 | 0.0007 | 302 / 210 / 210 |
| OXIDE | Au | 0.0000 | 0.0015 | 325 / 257 / 257 |
| LEACHED | Cu | 0.0000 | 0.0001 | 302 / 251 / 500 |
| LEACHED | Au | 0.0000 | 0.0008 | 355 / 288 / 500 |

All fits but one ended with a single spherical structure (AIC does not support a second one); the
stock Cu fit has two. The halo, supergene, oxide and leached ranges are long and some reach the
500 m bound, and the vertical ranges of the thin supergene and oxide sheets are tied to the
semi-major range (too few vertical pairs): in these domains the
variogram is dominated by a trend (grade decays smoothly away from the stock), and the fitted range
is a sign of non-stationarity, not a physical correlation length. A zero nugget in these domains is
also a result of the fit with 4 m composites, not a statement that the assays have no error (the
pooled duplicates show a HARD of 8.6-8.8 % at the 90th percentile). The stock has the clearest
structure, and its Au nugget is 46 % of the Au sill.

**Local ordinary kriging** (`LocalOrdinaryKriging`, own implementation behind the `GradeEstimator` port):

- Support: 10 m blocks estimated as the average of a 2 x 2 x 2 discretisation (8 points per
  block); the block-to-sample covariance and the block variance are computed with this
  discretisation. Chosen as the cheapest discretisation that is stable for a 10 m block against ranges
  of 120-500 m (a finer one costs about 3x the time without changing the means).
- Search: anisotropic ellipsoid, azimuth N315, radii from the variogram ranges clipped to 100-300 m;
  blocks with no composite within 150 m (Euclidean) are not estimated. A cKDTree on the coordinates scaled
  by the ellipsoid gives the neighbours; 4-24 samples per block, at most 4 per drillhole
  (so that one steeply-intersected hole cannot dominate).
- Only the blocks of the estimation domains within reach of data are estimated: 621,944 blocks of
  the 1.25 million in ground, in 305 s.
- Outputs per block: Cu_ok, Au_ok, kriging variance, slope of regression
  (Vann et al., 2003), number of samples and holes, mean distance to the nearest composite. The nugget is
  on the diagonal only; the covariance to the block excludes it. Negative estimates
  would be set to zero and counted: none occurred.
- NN and IDW estimators are run with the same search for validation only. The OK implementation is
  tested against hand-solved systems (two and three samples), exactness at a data point,
  symmetry, weight sum of one and a variance of zero for a point on a datum.

## 8. Validation of the estimate

All numbers: `outputs/estimation/validation_report.md`.

**Global mean (AC9, first criterion, ADR-0007).** The gate compares the kriged (OK) mean of the
estimated blocks with the **nearest-neighbour (polygonal) declustered mean** of the same blocks, within
5 % per main domain (POR_HYP, HALO_HYP, SUPERGENE) and element: the standard global-bias check of
resource estimation. The thin oxide and leached sheets are reported, not gated. The true mean (read from
the synthetic field, only to judge) is shown next to both.

| Domain | Element | OK | NN | OK vs NN | Gate | True | Cell-declustered composites | OK (informed) vs declustered |
|---|---|---:|---:|---:|:--:|---:|---:|---:|
| POR_HYP | Cu % | 0.309 | 0.320 | -3.2 % | pass | 0.244 | 0.307 | +1.4 % |
| POR_HYP | Au g/t | 0.277 | 0.268 | +3.2 % | pass | 0.221 | 0.292 | -2.7 % |
| HALO_HYP | Cu % | 0.024 | 0.024 | -0.1 % | pass | 0.024 | 0.027 | -4.0 % |
| HALO_HYP | Au g/t | 0.034 | 0.034 | -0.6 % | pass | 0.034 | 0.037 | -3.3 % |
| SUPERGENE | Cu % | 0.042 | 0.043 | -3.2 % | pass | 0.046 | 0.039 | +12.5 % |
| SUPERGENE | Au g/t | 0.046 | 0.047 | -2.2 % | pass | 0.043 | 0.042 | +17.3 % |
| OXIDE | Cu % | 0.019 | 0.023 | -16.7 % | not gated | 0.018 | 0.020 | +0.7 % |
| OXIDE | Au g/t | 0.038 | 0.038 | +0.1 % | not gated | 0.041 | 0.040 | -1.6 % |
| LEACHED | Cu % | 0.007 | 0.007 | -7.7 % | not gated | 0.008 | 0.008 | -13.9 % |
| LEACHED | Au g/t | 0.035 | 0.036 | -0.8 % | not gated | 0.038 | 0.040 | -10.7 % |

**Status: met.** OK is within 3.2 % of the NN mean in every gated domain and element (all estimated
blocks; the informed Inferred-or-better subset gives at most 3.2 % too). The thin oxide sheet is
reported, not gated, and OK is 16.7 % below NN for Cu there (9,767 blocks drawn from 625
composites; oxide Cu is erratic by construction). The **secondary diagnostic** is the cell-declustered
composite mean (cell size 200 m, no interior minimum in most cases, see Section 6); it differs from
OK by up to +17 % in the thin supergene blanket (232 composites). In the stock both OK and NN are
above the true mean (0.309 and 0.320 against 0.244 % Cu): see the limitation on the over-modelled
stock below. The report is `outputs/estimation/validation_report.md`.

**Swath plots** in X, Y and Z (OK, NN and composites, 40 m slices by default) are in
`outputs/estimation/swaths/`, one per domain and element plus an all-domain Cu and Au; OK follows NN
and the composites, with the lower variability of a smoothed estimate. A **visual check section**
(composites over blocks) is `visual_check_section.png`.

**Error against the true field** at the block centres (584,000 blocks; validation only; the truth
has point support, so part of the RMSE is the change of support and is shared by all methods):

| Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |
|---|---:|---:|---:|---:|---:|---:|
| Cu (%) | 0.0460 | 0.0598 | 0.0456 | +0.0039 | +0.0045 | 0.80 |
| Au (g/t) | 0.0405 | 0.0474 | 0.0396 | +0.0033 | +0.0031 | 0.81 |

OK beats NN in every domain and element (23 % lower RMSE for Cu); IDW is within 2 % of OK
(slightly better in total, worse in some domains); the second AC9 criterion (OK better than NN) is met. In the stock, OK RMSE is 0.185
against 0.243 (NN) for Cu, with a bias of +0.065 % Cu (OK mean 0.309 % against a true 0.244 %). The
cause is the geological model, not the kriging: the modelled stock is still too generous
(precision 0.75, Section 5), and a block is assigned to the stock, the richest domain, where the truth is
host rock with a lower grade. NN has the same bias (+0.076). This is a limitation of the domain
model that estimation cannot repair.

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

A block within 70 m (`low_confidence_radius_m`) of a hole whose orientation is only the planned one
(`survey_confidence = LOW`, Section 2) is capped at Inferred, whatever the rules above give: the
position of such a hole is not measured.

Tonnage uses block volume x assumed in-situ density (leached 2.3, oxide 2.4, supergene 2.5 t/m3;
hypogene by lithology: andesite 2.7, volcaniclastics 2.6, porphyry 2.65 t/m3). The densities are
assumptions, not measurements. CuEq (optional) uses Cu US$9,000/t, Au US$2,300/oz, recoveries 88 % Cu
and 70 % Au: assumed round numbers, not market quotes.

Headline (Indicated + Inferred, all domains; `outputs/estimation/resource_report.md` and
`resource_table.csv` have the table by domain, class and cut-off):

| Cu cut-off | Tonnes (Mt) | Cu (%) | Au (g/t) | Contained Cu (kt) | Contained Au (koz) |
|---:|---:|---:|---:|---:|---:|
| 0.2 % | 65.9 | 0.34 | 0.31 | 223 | 657 |
| 0.3 % | 32.1 | 0.43 | 0.40 | 140 | 409 |
| 0.4 % | 17.8 | 0.50 | 0.45 | 90 | 255 |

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
  the domain model, so the stock bias below passes the gate while sitting 27 % above the true mean (Cu).
  Cell declustering is sensitive to the clustering direction and to thin domains and is kept only as a
  diagnostic (ADR-0007).
- **Variograms are trend-dominated** in the halo and weathering domains (ranges at or near the 500 m
  bound, zero or tiny nugget). A trend model (universal kriging or a distance-to-stock covariate), or a
  normal-score transform with a proper non-stationary model, would be the next step.
- **Hard boundaries without a contact analysis.** Grade profiles across domain contacts were not
  studied; hard boundaries are assumed from the geology and the logs.
- **Domain error propagates.** The stock is over-modelled (precision 0.75) and its grade is biased
  high in the poorly informed blocks.
- **Block support is not change-of-support corrected.** The OK estimates are smooth; the grade-tonnage
  curve is a curve of estimated blocks, not of selective mining units.
- **Classification is illustrative.** It uses spacing and slope of regression only; no geological
  continuity assessment, no QA/QC confidence, no use of the measured densities, no metallurgy, no economic
  assessment, so it is not a reporting-code classification.
- **AC5**: no published numeric desurvey example was verified (Section 3).
