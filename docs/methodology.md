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
grid, `data/raw/truth/`), then drills it:

- 120 holes on a jittered pad grid of about 90 m inside a NW-elongated ellipse (azimuth N315),
  250-600 m deep, one downhole survey station every 30 m, 2 m sample intervals;
- a blind diorite-porphyry stock (steep, narrowing upward, elongated NW) in andesite and
  volcaniclastic host, cut by a barren dyke; hypogene Cu-Au mineralisation with a halo, overlain by
  a supergene blanket, an oxide zone and a leached cap;
- Cu (%) and Au (ppm = g/t) assays, lithology and weathering logs, and a QA/QC stream (CRMs,
  blanks, duplicates);
- 10 deliberately injected defect types (overlaps, gaps, reversed intervals, duplicate collars,
  below-detection strings, sentinel values, a collar elevation outlier, missing surveys, ...), a
  biased CRM batch and four contaminated blanks.

The true field is used only to **measure** results (model accuracy, estimation error). It is never
an input to modelling or estimation.

## 2. Validation, QA/QC and curation

**Validation** (`pgm validate`) runs one rule per defect type and reports 46 issues (27 errors,
19 warnings) in 122 collars, 28,952 assays: for example 6 overlapping intervals, 4 reversed
intervals, 3 intervals beyond the hole depth, 2 duplicate collars, 4 duplicate sample IDs, 6 sentinel
values (-999 style), 12 below-detection strings, 2 holes with no survey.

**QA/QC** (`pgm qaqc`): CRMs are control-charted against the certified value (warning beyond 2 SD,
fail beyond 3 SD; one biased batch, B0663, is flagged); blanks fail above 5x the detection limit
(four contaminated blanks found); field duplicates are assessed by HARD (half absolute relative
difference), 90th percentile 7.5 % for Cu and 9.4 % for Au, with 96.5 % (Cu) and 91.7 % (Au) of
pairs inside the 10 % limit. Control samples never enter the estimation data.

**Curation** (`pgm curate`) turns the raw database into a modelling database with every change
logged as a rule applied to a record (`outputs/curation/curation_log.csv`): below-detection strings
become half the detection limit (12), sentinels become missing (6), reversed intervals are swapped
(4), overlaps are trimmed (6), intervals beyond the hole are clipped (3), duplicate IDs renamed (4),
duplicate collars dropped (2), the elevation outlier repaired from neighbouring collars (1). Gaps
are kept as gaps (6, not invented). Two holes without a survey (BH070, BH111) are excluded because
they cannot be placed in 3D. Result: 118 holes, zero errors on re-validation.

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
block model carrying lithology, weathering and domain codes. The model honours the logs (99.2 % of
composites agree with the logged lithology) and generalises to held-out holes (every fifth hole
removed and refitted: 99.2 % agreement on 23 holes). Against the true geometry: lithology accuracy
98.0 %, weathering accuracy 99.6 %, topography RMSE 5.3 m. The stock (porphyry) has precision 0.77
and recall 0.88: about a quarter of the points modelled as stock are not stock in the truth, so
the modelled stock is generous. That matters in Section 8.

## 6. Estimation domains and exploratory analysis

Estimation domains come from the lithology and weathering codes (`outputs/estimation/eda_report.md`):

| Domain | Meaning | Composites | Holes | Cu mean / declustered (%) | Cu CV | Cu-Au r |
|---|---|---:|---:|---|---:|---:|
| POR_HYP | porphyry stock, hypogene | 1,975 | 43 | 0.424 / 0.362 | 0.44 | 0.79 |
| HALO_HYP | host-rock halo, hypogene | 10,026 | 118 | 0.081 / 0.049 | 1.19 | 0.93 |
| SUPERGENE | supergene blanket | 827 | 114 | 0.215 / 0.142 | 1.37 | 0.96 |
| OXIDE | oxide zone | 649 | 113 | 0.058 / 0.048 | 1.27 | 0.93 |
| LEACHED | leached cap | 388 | 114 | 0.016 / 0.010 | 0.98 | 0.94 |
| WASTE | barren dyke | 463 | n/a | not estimated | | |

The weathering domains (leached, oxide, supergene) are taken as such wherever they occur, whatever
the underlying lithology; the hypogene zone is split by lithology into the stock and the halo.
A weathering zone overprints the host, so a leached, oxide or supergene block belongs to that domain whatever its
lithology, and the dyke wins over everything. The three main domains (POR_HYP, HALO_HYP, SUPERGENE) carry
the acceptance gate; the thin oxide and leached sheets are reported but not gated.
Domain boundaries are **hard**: a block is estimated only from composites of its own domain. The
dyke is a hard boundary and is treated as waste (it is neither estimated nor does it feed any
neighbour).

**Declustering.** The pad drilling is denser in the core than in the halo, so the raw composite mean
overstates the mean grade (for example HALO_HYP Cu 0.081 % raw against 0.049 % declustered).
Cell declustering is implemented in-house: each composite gets a weight inversely proportional to
the number of composites in its cell; to remove the dependence on the grid origin the weights are
averaged over 16 shifted grids; the cell size is chosen from 20-200 m by the minimum declustered
mean rule. The chosen cell is **200 m, the upper limit of the candidate range, in nine of the ten
domain and element pairs** (only oxide Au has an interior minimum, at 150 m): the declustered mean
decreases monotonically with the cell size. This is a known weakness of the minimum-mean rule when the
data are clustered along one direction and the domains are thin shells. The cell-declustered values
are therefore a secondary diagnostic, not the acceptance reference (ADR-0007, Section 8).

**Cu-Au correlation** is strong in every domain (0.79 in the stock, 0.93-0.96 elsewhere), which is
what the generator builds in (gold follows copper). Cu and Au are still estimated separately, each
with its own variogram.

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
| POR_HYP | Cu | 0.0103 | 0.0301 | 165 / 152 / 500 |
| POR_HYP | Au | 0.0067 | 0.0282 | 122 / 255 / 500 |
| HALO_HYP | Cu | 0.0000 | 0.0136 | 391 / 172 / 500 |
| HALO_HYP | Au | 0.0000 | 0.0101 | 337 / 190 / 500 |
| SUPERGENE | Cu | 0.0000 | 0.1315 | 443 / 245 / 500 |
| SUPERGENE | Au | 0.0000 | 0.0276 | 365 / 243 / 500 |
| OXIDE | Cu | 0.0000 | 0.0089 | 500 / 227 / 335 |
| OXIDE | Au | 0.0000 | 0.0236 | 402 / 249 / 500 |
| LEACHED | Cu | 0.0000 | 0.00032 | 394 / 191 / 191 |
| LEACHED | Au | 0.0000 | 0.0244 | 379 / 194 / 194 |

All fits ended with a single spherical structure (AIC does not support a second one). The halo,
supergene, oxide and leached ranges are long and some reach the 500 m bound: in these domains the
variogram is dominated by a trend (grade decays smoothly away from the stock), and the fitted range
is a sign of non-stationarity, not a physical correlation length. A zero nugget in these domains is
also a result of the fit with 4 m composites, not a statement that the assays have no error (the
field duplicates show HARD of 7.5-9.4 % at the 90th percentile). The stock has the clearest
structure and a visible nugget (25 % of the Cu sill).

**Local ordinary kriging** (`LocalOrdinaryKriging`, own implementation behind the `GradeEstimator` port):

- Support: 10 m blocks estimated as the average of a 2 x 2 x 2 discretisation (8 points per
  block); the block-to-sample covariance and the block variance are computed with this
  discretisation. Chosen as the cheapest discretisation that is stable for a 10 m block against ranges
  of 120-500 m (a finer one costs about 3x the time without changing the means).
- Search: anisotropic ellipsoid, azimuth N315, radii from the variogram ranges clipped to 100-300 m;
  blocks with no composite within 150 m (Euclidean) are not estimated. A cKDTree on the coordinates scaled
  by the ellipsoid gives the neighbours; 4-24 samples per block, at most 4 per drillhole
  (so that one steeply-intersected hole cannot dominate).
- Only the blocks of the estimation domains within reach of data are estimated: 608,974 blocks of
  the 1.2 million, in 309 s.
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
| POR_HYP | Cu % | 0.356 | 0.361 | -1.6 % | pass | 0.306 | 0.362 | +0.8 % |
| POR_HYP | Au g/t | 0.306 | 0.306 | -0.0 % | pass | 0.263 | 0.328 | -3.4 % |
| HALO_HYP | Cu % | 0.038 | 0.038 | +1.6 % | pass | 0.037 | 0.049 | -8.8 % |
| HALO_HYP | Au g/t | 0.043 | 0.043 | +0.8 % | pass | 0.042 | 0.052 | -6.6 % |
| SUPERGENE | Cu % | 0.138 | 0.137 | +0.3 % | pass | 0.134 | 0.142 | +5.9 % |
| SUPERGENE | Au g/t | 0.074 | 0.073 | +0.9 % | pass | 0.073 | 0.075 | +5.4 % |
| OXIDE | Cu % | 0.040 | 0.040 | -0.8 % | not gated | 0.038 | 0.048 | -9.6 % |
| OXIDE | Au g/t | 0.067 | 0.067 | +0.6 % | not gated | 0.067 | 0.080 | -10.7 % |
| LEACHED | Cu % | 0.012 | 0.012 | -0.9 % | not gated | 0.012 | 0.010 | +33.1 % |
| LEACHED | Au g/t | 0.101 | 0.101 | -0.1 % | not gated | 0.108 | 0.085 | +26.3 % |

**Status: met.** OK is within 1.6 % of the NN mean in every domain and element (all estimated blocks;
the informed Inferred-or-better subset gives the same result, at most 1.6 %). The **secondary
diagnostic** is the cell-declustered composite mean (cell size 200 m, no interior minimum in nine of
ten cases, see Section 6): against it only the stock passes, and it differs by up to +33 % in the thin
leached sheet; the gap measures the weakness of cell declustering on thin trend-dominated shells, not
a bias of the estimator, because OK and NN (two independent estimators) agree and both sit close to
the true mean in the halo, the supergene blanket, the oxide and the leached sheets. In the stock both
OK and NN are above the true mean (0.356 and 0.361 against 0.306 % Cu): see the limitation on the
over-modelled stock below. The report is `outputs/estimation/validation_report.md`.

**Swath plots** in X, Y and Z (OK, NN and composites, 40 m slices by default) are in
`outputs/estimation/swaths/`, one per domain and element plus an all-domain Cu and Au; OK follows NN
and the composites, with the lower variability of a smoothed estimate. A **visual check section**
(composites over blocks) is `visual_check_section.png`.

**Error against the true field** at the block centres (580,000 blocks; validation only; the truth
has point support, so part of the RMSE is the change of support and is shared by all methods):

| Element | OK RMSE | NN RMSE | IDW RMSE | OK bias | NN bias | OK r |
|---|---:|---:|---:|---:|---:|---:|
| Cu (%) | 0.0445 | 0.0527 | 0.0468 | +0.0042 | +0.0040 | 0.91 |
| Au (g/t) | 0.0410 | 0.0482 | 0.0428 | +0.0038 | +0.0035 | 0.88 |

OK beats NN in every domain and element (about 15 % lower RMSE for Cu), as it should: the
second AC9 criterion is met. In the stock, OK RMSE is 0.152 against 0.177 (NN) for Cu, with a bias
of +0.055 % Cu: the OK mean in the informed stock blocks (0.365 %) is higher than the true mean of the same
blocks (0.320 %). The cause is the geological model, not the kriging: the modelled stock is too generous
(precision 0.77), and the block is assigned to the stock, the richest domain, where the truth is host
rock with a lower grade. NN has the same bias (+0.060). This is a limitation of the domain model that
estimation cannot repair.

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

Tonnage uses block volume x assumed in-situ density (leached 2.3, oxide 2.4, supergene 2.5 t/m3;
hypogene by lithology: andesite 2.7, volcaniclastics 2.6, porphyry 2.65 t/m3). The densities are
assumptions, not measurements. CuEq (optional) uses Cu US$9,000/t, Au US$2,300/oz, recoveries 88 % Cu
and 70 % Au: assumed round numbers, not market quotes.

Headline (Indicated + Inferred, all domains; `outputs/estimation/resource_report.md` and
`resource_table.csv` have the table by domain, class and cut-off):

| Cu cut-off | Tonnes (Mt) | Cu (%) | Au (g/t) | Contained Cu (kt) | Contained Au (koz) |
|---:|---:|---:|---:|---:|---:|
| 0.2 % | 113.9 | 0.364 | 0.301 | 414.8 | 1,103 |
| 0.3 % | 63.3 | 0.457 | 0.369 | 289.0 | 750 |
| 0.4 % | 36.0 | 0.542 | 0.427 | 195.3 | 495 |

At 0.2 % Cu the Indicated part is 86.4 Mt at 0.381 % Cu and 0.317 g/t Au; the stock holds 71.9 Mt
(Indicated + Inferred) at 0.377 % Cu. The grade-tonnage curve and the comparison with the 422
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
  the domain model, so the stock bias below passes the gate while sitting 16 % above the true mean.
  Cell declustering is sensitive to the clustering direction and to thin domains and is kept only as a
  diagnostic (ADR-0007).
- **Variograms are trend-dominated** in the halo and weathering domains (ranges at or near the 500 m
  bound, zero nugget). A trend model (universal kriging or a distance-to-stock covariate), or a
  normal-score transform with a proper non-stationary model, would be the next step.
- **Hard boundaries without a contact analysis.** Grade profiles across domain contacts were not
  studied; hard boundaries are assumed from the geology and the logs.
- **Domain error propagates.** The stock is over-modelled (precision 0.77) and its grade is biased
  high in the poorly informed blocks.
- **Block support is not change-of-support corrected.** The OK estimates are smooth; the grade-tonnage
  curve is a curve of estimated blocks, not of selective mining units.
- **Classification is illustrative.** It uses spacing and slope of regression only; no geological
  continuity assessment, no QA/QC confidence, no density measurements, no metallurgy, no economic
  assessment, so it is not a reporting-code classification.
- **AC5**: no published numeric desurvey example was verified (Section 3).
