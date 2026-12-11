# Exploration targeting (UC-4)

Knowledge-driven prospectivity for the fictional Bukit Hijau porphyry prospect. All inputs are
synthetic; the result shows the method, not a real target. Run `uv run pgm target`.

## Method

1. **Evidence layers** (all on the 25 m UTM grid of the magnetic survey, EPSG:9490):
   - *Geochemical index.* The **soil survey alone** is gridded (AC81, ADR-0025): log10
     concentrations of Au, Mo and Cu are converted to robust z-scores (median and MAD x 1.4826),
     clipped to [-2, 8] and averaged (additive index, equal weights), then interpolated (linear,
     convex hull of the samples). Soil is a regular, systematic sample of one medium. **Rock chips
     are not gridded and not pooled with it:** they are biased outcrop samples (taken where rock
     is exposed, often where it looks altered) with a different support from a soil sample, and
     their robust z-scores belong to another population. They are posted as points on the
     prospectivity map and in the `geochem_rockchip_pt` layer, and they are listed in the
     targeting report as evidence for the geologist to read, not as model input. An earlier
     version pooled the two media; on the default data the soil-only index differs from the pooled
     one in 38 % of the evaluated cells by more than 0.01 z, yet the layer AUC alone is the same
     to three decimals (0.953 against 0.953). Cu is included although the leached cap
     depletes it, because the index averages three elements: Au and Mo carry the cap.
   - *Magnetic response.* The **analytic signal** (nT/m) computed from the gridded residual
     total field (FFT gradients after an upward continuation of half a line spacing). At this
     magnetic latitude (WMM-2025 inclination -18.999 deg, ADR-0020) the field of a body is a dipole
     with a trough on its south side, so the raw total-field maximum is displaced from the
     source and reduction to the pole is unstable; the analytic signal and the tilt derivative
     (`geophys_mag_tilt.tif`) depend little on the magnetisation direction. The synthetic
     survey is forward-modelled for induced magnetisation in that field (42080 nT), so the
     analytic signal is computed from a realistic anomaly, not relabelled from a symmetric one
     (`domain/magnetics.py`). The old TMI ramp stays available (`gis.targeting.magnetic_evidence:
     tmi`).
   - *Distance to the intrusive contact.* The outline is the convex hull of plan positions of
     drill intercepts logged as intrusion (`POR`): interpreted from drilling only. The truth
     field and the generator geometry are not used.
   - *Distance to structures.* The mapped dyke trend (strike and offset from the structural
     map). The dyke is barren in this deposit, so its weight is low.
2. **Fuzzy membership** (linear ramps, 0..1):

   | Evidence | Membership 0 at | Membership 1 at |
   |---|---|---|
   | geochem index (mean z) | 0.5 | 3.0 |
   | magnetic analytic signal (nT/m) | 0.3 | 1.5 |
   | signed distance to contact | 300 m outside | contact or inside |
   | distance to dyke trend | 400 m | 0 m |

3. **Overlay: weighted fuzzy gamma**, gamma = 0.8. With weights w normalised to 1:
   `prod = prod(mu_i ** w_i)` (weighted AND), `sum = 1 - prod((1 - mu_i) ** w_i)` (weighted OR),
   `score = sum ** gamma * prod ** (1 - gamma)`. Memberships are floored at 0.01 so a missing
   clue does not veto the rest.

   | Evidence | Weight | Why |
   |---|---|---|
   | geochem | 0.35 | direct signal of the system, but surface and leached |
   | contact | 0.30 | porphyry mineralisation sits in and around the stock |
   | magnetic | 0.25 | magnetite-bearing potassic core, a robust proxy |
   | structure | 0.10 | controls fluid flow, but the mapped dyke is barren |

   The weights and ramps are expert judgements fixed in `configs` before the validation was
   looked at; they were not tuned to the AUC.
4. **Targets.** Cells with score >= 0.5 are grouped (4-connected), regions below 1 ha dropped,
   the rest ranked by integrated score (sum of score x cell area, so size and intensity both
   count; at most five). Each target carries a rationale with the two strongest evidence layers
   and whether its centre lies inside the drilled intrusive outline. Polygons go to the layer
   `target_drill_pl`; the table is `outputs/targets/targets.csv`.

## Validation

The *true mineralised footprint* is the plan area where the **mean true Cu over the top 100 m
below the stock apex** is at least **0.30 %**, taken from the generator's truth field
(`data/raw/truth/true_field.npz`). The truth is read only by the validation step: tests show the
prospectivity does not change when the truth file changes. Metric: ROC AUC (Mann-Whitney
rank form, own implementation) over all grid cells covered by the truth grid; the acceptance
threshold is 0.80 (AC19).

Result on the integrated default run (2026-12-11): ROC AUC = **0.983** (18 footprint cells, 1.1 ha,
of 2,308 evaluated cells); the ci-small configuration passes the same threshold in the tests.

### How certain is the AUC? (AC81)

The report gives a seeded percentile bootstrap interval (2,000 resamples, seed
`gis.targeting.cv_seed`, 95 %) and the number of positive cells next to the AUC:

| Interval | Lower | Upper | Scorable resamples |
|---|---|---|---|
| resampling cells one by one | 0.977 | 0.988 | 2,000 of 2,000 |
| resampling whole 100 m blocks | 0.969 | 0.996 | 1,960 of 2,000 |

The AUC rests on **18 positive cells** (against 2,290 negative cells). That is few, and it
matters in three ways. First, the AUC is the probability that a positive cell outscores a
negative one, so with 18 positives one cell can move it by about a thousandth and the whole
statistic is carried by a compact cluster, not by many independent places. Second, the
cell-by-cell interval treats neighbouring cells as independent; they are strongly correlated (a
25 m cell has near-identical neighbours), so that interval is optimistic and the block interval is
the one to quote: **0.983, 95 % interval 0.969 to 0.996**. Third, the four spatial folds hold 3, 3,
10 and 2 positive cells, so the spread of the fold AUCs (0.979 to 0.995) is mostly the noise of
tiny counts, not a difference in skill. A resample without a positive cell has no AUC and is
skipped; with fewer positives that happens more often (40 of 2,000 block resamples here).
The ci-small configuration has only 5 positive cells and the same caveat applies more strongly.

### Does the drilling-derived contact layer contribute?

The contact layer is built from the drilled intrusive outline, so the headline AUC is partly
circular. The AUC of the same score **without** it is 0.982, so the layer adds **+0.001**. It is
not useless on its own (AUC 0.986, the best single layer) but it is **redundant**: it correlates
+0.90 with the geochemical layer, and the other layers already rank the footprint. An earlier
version of this page gave 0.990 both with and without the layer.

| Layer | AUC alone | AUC of the model without it |
|---|---|---|
| geochemical index | 0.953 | 0.984 |
| magnetic analytic signal | 0.985 | 0.978 |
| contact | 0.986 | 0.982 |
| dyke trend | 0.789 | 0.986 |

The dyke trend lowers the AUC slightly (the dyke is barren, and the low weight 0.10 keeps the
cost small). With the old TMI ramp instead of the analytic signal
(`gis.targeting.magnetic_evidence: tmi`) the magnetic layer scores 0.451 alone and the model 0.951
(measured on a scratch copy of the integrated phase-3 run, 2026-12-11; not re-measured on phase 4, whose AUC with the analytic signal is the same 0.983):
a raw total-field ramp is a poor proxy at low magnetic latitude.

### Success-rate curve

The share of the true footprint inside the highest-scored share of the area: 100 % in the top 5 %
of the area, with or without the contact layer. The full curve is in
`outputs/targets/success_rate.csv`.

### Blocked spatial cross-validation

Neighbouring cells are strongly correlated, so a random split of cells overstates skill. Whole
squares of 100 m (the soil sample spacing) are held out in four folds; the squares of the compact
footprint are dealt to different folds so that each fold tests part of it. The expert-weight model
has nothing to fit and is scored on the held-out squares; a ridge logistic model is fitted on the
other squares (with and without the contact layer) and scored on the same ones.

Folds hold 3, 3, 10 and 2 positive cells.

| Method | Mean AUC over 4 folds (sd) |
|---|---|
| expert weights | 0.986 (0.008) |
| expert weights, no contact | 0.986 (0.008) |
| logistic, fitted on the other blocks | 0.985 (0.006) |
| logistic, no contact | 0.985 (0.007) |

The spread between folds (0.979 to 0.995 for the expert weights) is the honest uncertainty of the
headline figure. Block size matters with a 1.1 ha footprint: with a one-block buffer, squares of
50, 100 or 250 m leave no fold with a positive cell in training, so the default is 100 m and no
buffer (`gis.targeting.cv_*`). The buffer is available for larger footprints. The logistic coefficients are not interpreted: with collinear layers (geochemistry and
contact) they are unstable.

## Limits

- The surface data were generated with the same stock geometry as the truth field, so a high AUC
  shows that the method recovers a footprint from consistent data; it is not evidence that it
  would find a blind deposit under real, noisier conditions.
- The footprint is small (1.1 ha) against the survey (144 ha), so AUC is dominated by
  true negatives; the ranked target (about 20 ha) is larger than the footprint by design (it is
  a drill-target envelope, not a resource outline).
- There is one deposit, so there is one dominant target. The ranking logic is tested on
  synthetic grids with several regions (`tests/unit/domain/test_targeting_maths.py`).
