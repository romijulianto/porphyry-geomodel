# Exploration targeting (UC-4)

Knowledge-driven prospectivity for the fictional Bukit Hijau porphyry prospect. All inputs are
synthetic; the result shows the method, not a real target. Run `uv run pgm target`.

## Method

1. **Evidence layers** (all on the 25 m UTM grid of the magnetic survey, EPSG:9490):
   - *Geochemical index.* For soil and rock-chip samples separately, log10 concentrations of
     Au, Mo and Cu are converted to robust z-scores (median and MAD x 1.4826), clipped to
     [-2, 8] and averaged (additive index, equal weights). The two media are pooled and
     interpolated (linear, convex hull of the samples). Cu is included although the leached cap
     depletes it, because the index averages three elements: Au and Mo carry the cap.
   - *Magnetic response.* The **analytic signal** (nT/m) computed from the gridded residual
     total field (FFT gradients after an upward continuation of half a line spacing). At this
     magnetic latitude (inclination about -26 deg, illustrative) the field of a body is a dipole
     with a trough on its south side, so the raw total-field maximum is displaced from the
     source and reduction to the pole is unstable; the analytic signal and the tilt derivative
     (`geophys_mag_tilt.tif`) depend little on the magnetisation direction. The synthetic
     survey is forward-modelled for induced magnetisation at that inclination, so the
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

Result on the default configuration: ROC AUC = **0.982** (64 footprint cells, 4.0 ha, of 2,308
evaluated cells); the ci-small configuration passes the same threshold in the tests.

### Does the drilling-derived contact layer contribute?

The contact layer is built from the drilled intrusive outline, so the headline AUC is partly
circular. The AUC of the same score **without** it is 0.978, so the layer adds **+0.003**. It is
not useless on its own (AUC 0.986, the best single layer) but it is **redundant**: it correlates
+0.90 with the geochemical layer, and the other layers already rank the footprint. An earlier
version of this page gave 0.990 both with and without the layer.

| Layer | AUC alone | AUC of the model without it |
|---|---|---|
| geochemical index | 0.962 | 0.983 |
| magnetic analytic signal | 0.980 | 0.979 |
| contact | 0.986 | 0.978 |
| dyke trend | 0.759 | 0.984 |

The dyke trend lowers the AUC slightly (the dyke is barren, and the low weight 0.10 keeps the
cost small). With the old TMI ramp instead of the analytic signal the magnetic layer scores 0.559
alone and the model 0.957: a raw total-field ramp is a poor proxy at low magnetic latitude.

### Success-rate curve

The share of the true footprint inside the highest-scored share of the area: 83 % in the top 5 %
of the area (74 % without the contact layer) and 100 % in the top 10 %. The full curve is in
`outputs/targets/success_rate.csv`.

### Blocked spatial cross-validation

Neighbouring cells are strongly correlated, so a random split of cells overstates skill. Whole
squares of 100 m (the soil sample spacing) are held out in four folds; the squares of the compact
footprint are dealt to different folds so that each fold tests part of it. The expert-weight model
has nothing to fit and is scored on the held-out squares; a ridge logistic model is fitted on the
other squares (with and without the contact layer) and scored on the same ones.

| Method | Mean AUC over 4 folds (sd) |
|---|---|
| expert weights | 0.981 (0.019) |
| expert weights, no contact | 0.977 (0.020) |
| logistic, fitted on the other blocks | 0.988 (0.010) |
| logistic, no contact | 0.981 (0.016) |

The spread between folds (0.95 to 0.99) is the honest uncertainty of the headline figure. Block
size matters with a 4 ha footprint: with a one-block buffer, 250 m squares leave no fold with a
positive cell in training and 100 m squares leave one scored fold, so the default is 100 m and no
buffer (`gis.targeting.cv_*`); 50 m squares with a one-block buffer scored all four folds
(expert weights 0.982). The buffer is available for larger
footprints. The logistic coefficients are not interpreted: with collinear layers (geochemistry and
contact) they are unstable.

## Limits

- The surface data were generated with the same stock geometry as the truth field, so a high AUC
  shows that the method recovers a footprint from consistent data; it is not evidence that it
  would find a blind deposit under real, noisier conditions.
- The footprint is small (4 ha) against the survey (144 ha), so AUC is dominated by
  true negatives; the ranked target (about 19 ha) is larger than the footprint by design (it is
  a drill-target envelope, not a resource outline).
- There is one deposit, so there is one dominant target. The ranking logic is tested on
  synthetic grids with several regions (`tests/unit/domain/test_targeting_maths.py`).
