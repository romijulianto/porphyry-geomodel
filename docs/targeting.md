# Exploration targeting (UC-4)

Knowledge-driven prospectivity for the fictional Bukit Hijau porphyry prospect. All inputs are
synthetic; the result shows the method, not a real target. Run `uv run pgm target`.

## Method

1. **Evidence layers** (all on the 25 m UTM grid of the magnetic survey, EPSG:32750):
   - *Geochemical index.* For soil and rock-chip samples separately, log10 concentrations of
     Au, Mo and Cu are converted to robust z-scores (median and MAD x 1.4826), clipped to
     [-2, 8] and averaged (additive index, equal weights). The two media are pooled and
     interpolated (linear, convex hull of the samples). Cu is included although the leached cap
     depletes it, because the index averages three elements: Au and Mo carry the cap.
   - *Magnetic response.* Gridded synthetic residual TMI (RTP-equivalent: simulated as a symmetric anomaly; a real
     reduction to the pole is unstable at this low magnetic latitude).
   - *Distance to the intrusive contact.* The outline is the convex hull of plan positions of
     drill intercepts logged as intrusion (`POR`): interpreted from drilling only. The truth
     field and the generator geometry are not used.
   - *Distance to structures.* The mapped dyke trend (strike and offset from the structural
     map). The dyke is barren in this deposit, so its weight is low.
2. **Fuzzy membership** (linear ramps, 0..1):

   | Evidence | Membership 0 at | Membership 1 at |
   |---|---|---|
   | geochem index (mean z) | 0.5 | 3.0 |
   | TMI (nT) | 20 | 250 |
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

Result on the default configuration: ROC AUC = 0.990 (64 footprint cells, 4.0 ha, of 2,308
evaluated cells); the ci-small configuration passes the same threshold in the tests.

The **contact** layer is built from the drilled intrusive outline, so the figure above is partly
circular. The report therefore also gives the AUC of the same fuzzy score **without the
drilling-derived contact layer** (surface geochemistry, magnetics and the mapped dyke trend only):
0.990 as well. That does not make the result a blind test: the surface data are generated from the
same stock geometry as the truth field. It is a **consistency check, not a blind test**.

## Limits

- The surface data were generated with the same stock geometry as the truth field, so a high AUC
  shows that the method recovers a footprint from consistent data; it is not evidence that it
  would find a blind deposit under real, noisier conditions.
- The footprint is small (4 ha) against the survey (144 ha), so AUC is dominated by
  true negatives; the ranked target (about 19 ha) is larger than the footprint by design (it is
  a drill-target envelope, not a resource outline).
- There is one deposit, so there is one dominant target. The ranking logic is tested on
  synthetic grids with several regions (`tests/unit/domain/test_targeting_maths.py`).
