# Data quality: validation rules, the blind defect test, the assay store and the umpire check

All data are synthetic and the location is fictional. This page describes what the validator
checks (spec 004, AC61), how well it finds defects it was not written against (AC62), and, since
spec 005 workstream D, how the assay store is checked (AC97) and how the routine laboratory is
compared with a second one (AC98).

## 1. Plausibility rules (AC61)

`pgm validate` runs the structural rules of spec 002 (intervals, keys, sentinels, orphans) and the
plausibility rules below. A plausibility rule asks a person to look; none is a regulatory limit.
Every threshold is in `configs/default.yaml` under `validation:` with the source of the number next to
it, and in `application/validation/thresholds.py`. A project with real data replaces them.

| Rule (defect type) | What it flags | Threshold (config key) | Source of the value |
|---|---|---|---|
| `dogleg_severity` | dogleg between two survey stations above the limit, minimum curvature | 3.0 deg per 30 m (`dogleg_max_deg_per_30m`) | assumed alert level for diamond holes; clean synthetic holes peak at 1.4 |
| `azimuth_jump` | azimuth change between stations above the limit (not near vertical) | 10 deg (`azimuth_jump_max_deg`), skipped above 85 deg dip | assumed; clean peak 2.2 deg |
| `dip_outside_envelope` | station dip away from the collar's planned dip | 10 deg (`dip_envelope_deg`) | assumed; clean peak 4.3 deg |
| `survey_beyond_depth` | a station deeper than the hole | hole depth | by definition |
| `negative_assay_value` | a negative result that is not a coded sentinel (-99 style) | 0 | by definition |
| `assay_above_bound` | Cu or Au above a physical bound | 35 % Cu (`cu_pct_max`), 100 g/t Au (`au_ppm_max`) | chalcopyrite is 34.6 % Cu by stoichiometry; the Au bound is assumed |
| `assay_unit_confusion` | a batch whose median is far above the global median (ppm read as %, ppb as g/t) | ratio 100 (`batch_median_ratio_max`), at least 10 results (`batch_min_samples`) | clean batches reach 29x; a unit change is 10 000x or 1 000x |
| `reported_before_received` | a result reported before the sample was received | 0 days | by definition |
| `received_before_drilled` | a sample received before its hole was drilled | 0 days; uses `drilled_on` of the collar | by definition; the collar table carries a drill date, so the rule is active |
| `sample_length_outlier` | a sample much longer or shorter than the hole's median | 2.5x and 0.25x (`sample_length_*_factor`) | assumed |
| `recovery_out_of_bounds` | core recovery or RQD outside 0 to 100 % | 0 and 100 | by definition |
| `density_out_of_bounds` | dry bulk density outside the plausible range | 1.5 and 4.5 t/m3 (`density_*_t_m3`) | assumed handbook range, not re-checked against a cited source |
| `collar_outside_permit` | a collar outside the permit polygon | the permit outline | the fictional permit of `permit_boundary_pl` |

On the clean synthetic dataset and on the original defect set (spec 002) the new rules raise no
issue that is not an injected defect (`test_ac3_validator_counts_match_the_manifest` in `tests/integration/test_synthetic_dataset.py`, and a zero baseline in `pgm blind`).

**What the site claims (AC91, ADR-0029).** The home page does not state that injected defects are
"all detected" as a fixed sentence. It matches each defect of the generator's manifest to the issue
or QA/QC flag of the same run and prints "all N injected defects of K types found by rules written
for those types" (or "D of N" when some are missed), and next to it the blind-set result of the
same configuration ("blind set: D of N found (P %), F false positives"). The first number only
shows that each rule finds the case it was written for; the second is the one that measures
defects of kinds nobody wrote a rule for. On the default run they are 53 of 53 (13 types) and 61 of
87 (70 %) with 0 false positives.

## 2. The blind defect set (AC62)

**Why.** The original defect injector and the validation rules were written together, so a high
recall against that set shows only that the rules do what their author meant. A second injector,
with its own seed and its own catalogue, asks a different question: what happens to defects of
kinds nobody wrote a rule for?

**Method.**

1. `infrastructure/synthetic/blind_defects.py` has its own catalogue of 23 defect types, seeded
   separately (`validation.blind.seed`, default 4410271; it shares nothing with `synth.seed` or
   with `defects.py`). It starts from the clean dataset, never from the original defective one,
   in the schema the surveyors deliver (spec 004, AC64 and AC65): the collar defects change the
   SRGI2013 fix and the ellipsoidal height, the survey defects change the reading in its own north
   reference, and the validator sees them after the conversion to the mine grid on load.
2. Each defect goes to its own hole, or to its own batch for a laboratory-level change, so that an
   issue can be attributed to one defect. The injector records what it did (type, table, hole,
   keys); that record is the answer key.
3. 4 defects of each hole-level type and 3 of each batch-level type are injected: 87 in all.
4. The validator runs on the result (`pgm blind`). An injected defect is **detected** when at least
   one issue falls on its hole (or its keys). An issue on no injected defect is a **false
   positive**. The same validator is also run on the clean data before injection: **baseline 0 issues**.
5. The set is written to `data/blind/` (git-ignored); `outputs/blind/` holds the recall table,
   `blind_recall.json` and the issue list. The rules were not changed after the run.

Of the 23 types, 6 are variants of the original ones (a swapped from/to, a duplicated assay row,
a collar height in feet, a negative grade, a station beyond the hole, a whitespace in the hole
id), 9 are new types for which a rule exists, and 8 are types for which no rule was written. One
of those 8 came with the delivered schema at integration (ADR-0026): `height_without_geoid`, an
orthometric height delivered in the ellipsoidal-height column, the usual GNSS height mistake; it
lowers the collar by the geoid undulation (about 48 m at the site).

**Result** (default seed, default configuration; `pgm blind`):

| Defect type | Injected | Detected | Recall | Found by |
|---|---:|---:|---:|---|
| swapped_from_to | 4 | 4 | 100 % | `from_ge_to` |
| duplicated_assay_row | 4 | 4 | 100 % | `overlapping_interval` |
| collar_elevation_feet | 4 | 4 | 100 % | `collar_elevation_outlier` |
| negative_grade | 4 | 4 | 100 % | `negative_assay_value` |
| survey_beyond_hole | 4 | 4 | 100 % | `survey_beyond_depth` |
| hole_id_whitespace | 4 | 4 | 100 % | `orphan_record`, `interval_gap` |
| collar_xy_swapped | 4 | 4 | 100 % | `collar_outside_permit`, `collar_elevation_outlier` |
| height_without_geoid (no rule written for it) | 4 | 4 | 100 % | `collar_elevation_outlier` |
| dip_sign_flip | 4 | 4 | 100 % | `dip_outside_envelope`, `dogleg_severity` |
| azimuth_reversed | 4 | 4 | 100 % | `azimuth_jump`, `dogleg_severity` |
| density_decimal_slip | 4 | 4 | 100 % | `density_out_of_bounds` |
| recovery_over_100 | 4 | 4 | 100 % | `recovery_out_of_bounds` |
| merged_long_sample | 4 | 4 | 100 % | `sample_length_outlier` |
| batch_cu_in_ppm | 3 | 3 | 100 % | `assay_unit_confusion`, `assay_above_bound` |
| batch_au_in_ppb | 3 | 3 | 100 % | `assay_unit_confusion`, `assay_above_bound` |
| batch_date_typo | 3 | 3 | 100 % | `reported_before_received` |
| **cell_decimal_shift** (one Cu x 10) | 4 | **0** | **0 %** | no rule |
| **duplicated_survey_station** | 4 | **0** | **0 %** | no rule |
| **lith_code_typo** | 4 | **0** | **0 %** | no rule in the validator |
| **hole_type_typo** | 4 | **0** | **0 %** | no rule in the validator |
| **status_value_conflict** (NS with values) | 4 | **0** | **0 %** | no rule |
| **batch_lab_method_changed** | 3 | **0** | **0 %** | no rule |
| **duplicate_certificate_no** | 3 | **0** | **0 %** | no rule |
| **all** | **87** | **61** | **70 %** | |

Issues raised: 328; **false positives: 0**; baseline on the clean data: 0, although the clean data
now hold 47 magnetite-disturbed magnetic stations (their azimuths stay inside the jump and dogleg
limits once converted to the mine grid). On the phase-3 data a second seed (91) gave the same
split: 61 of 87, 0 false positives (367 issues). Measured on the integrated default run of spec 005
(2026-12-11), the same split as on the merged phase-3 data; WS-D measured 57 of 83 on the earlier
schema, without the new type.

**How to read this.**

- The overall 70 % is not a general recall of the validator. It is the share of this catalogue that
  a rule reaches. The 15 types with a rule are found every time (57 of 57); of the 8 types without
  one, the height mistake is found by the collar-elevation rule (4 of 4) because a 48 m drop is far
  outside its 10 m limit, and the other 7 are never found (0 of 26). The first number says the rules work; it does not say they generalise.
  The second says where the coverage ends. The injector and the rules have one author, so the set
  is blind only to the extent that types were added for which no rule existed.
- Two of the misses (`lith_code_typo`, `hole_type_typo`) are caught elsewhere: `pgm standards check`
  tests code-list membership on the published GeoPackage and PostgreSQL foreign keys refuse them. The
  validator does not test code lists on the raw tables.
- A misplaced decimal in one Cu result (`cell_decimal_shift`) is inside the plausible range
  (a x 10 of 0.3 % Cu is 3 %), so a range rule cannot see it; it needs a comparison with the
  neighbouring samples or with the other elements. This is a limit of range checks, not an omission.
- `duplicated_survey_station`, `status_value_conflict`, `batch_lab_method_changed` and
  `duplicate_certificate_no` are simply not checked. Rules for them are listed as TD-018; they were
  not added after the run, so that the number above stays a measurement.

**Reproduce:** `uv run pgm blind` (default seed) or `uv run pgm blind --seed 91`. Counts per type
can be set in `validation.blind.counts`.

## 3. The assay store: what is checked and what a re-assay changes (AC97)

The delivery has three tables, `sample`, `dispatch` and `result` (ADR-0031). The validator checks
them against each other: a result whose batch the sample was never sent to
(`result_without_dispatch`), a dispatch of a sample that does not exist
(`dispatch_without_sample`), a unit that does not belong to the element, Cu in percent and Au in g/t
(`result_unit_mismatch`), and a re-assay or umpire result for a sample that has no original
(`check_without_original`). The default delivery raises none of them; they are tested on constructed
deliveries (`tests/unit/application/test_store_rules.py`).

**The best value** is chosen per sample and element by one rule (`domain/assay_store.py`, the view
`v_best_value` in PostGIS): an accepted re-assay beats the original, an umpire or duplicate result is
never chosen, a quarantined, sentinel or missing result is never chosen. For a sample with no
re-assay the best value is its original, so compositing receives the same values as before: on the
default run of the assay-store workstream 15,421 of the 15,451 composites were identical to the
run before the store (to 1e-9);
the 30 that differ lie in five holes, the ones with a re-assay (`tests/integration/test_assay_store.py`
proves the same on the small run).

**Re-assays on the default run.** The generator returns a re-assay for every sample on the QA/QC
request list and for no other (52 samples: the 40 of the failed batch B0662 and the 12 routine
samples next to the four contaminated blanks), in two new batches `R0001` and `R0002` with two CRM
inserts each. The value is the clean (pre-bias) value times a lognormal error of 3 %. Against the
original as reported:

| Reason | Samples | Cu mean change | Cu range | Au mean change | Au range |
|---|---:|---:|---:|---:|---:|
| Failed batch B0662 (Cu +10.6 % biased) | 40 | -10.3 % | -15.9 % to -4.5 % | -8.4 % | -14.6 % to 0.0 % |
| Next to a contaminated blank | 12 | -0.5 % | -3.5 % to +5.8 % | -0.4 % | -3.8 % to +6.4 % |
| All | 52 | -8.0 % (median -9.1 %) | largest 15.9 % | -6.5 % (median -7.5 %) | largest 14.6 % |

All 52 samples change (104 values). The 40 failed-batch samples are the 80 m of BH108 that the
default quarantine policy would have held out of the extract: with the re-assay they carry a value
again, 10 % lower than the biased original, so that metal is no longer missing and no longer
overstated (in the earlier extract they were quarantined, so the composites there were empty). The
Cu metal (length x grade) of the 52 samples is 30.8 % m as reported and 30.5 % m after the re-assay.
The effect per sample is `reassay_effect.csv`, and the curation report has the table.

**Limits of the model.** A re-assay is generated from the clean value, so it recovers the truth to
within its own 3 % scatter; a real re-assay of a sample whose original was wrong has the same
error as any other analysis. The original results carry only the batch bias and no random
laboratory noise, QC inserts are not rows of `result`, and the error is the same for every grade
(TD-033, TD-034).

## 4. The umpire check (AC98)

**What it asks.** A second laboratory re-analyses a share of the pulps. The question is whether the
routine laboratory (`LFN`) and the umpire (`UMP`) agree: not which of the two is right, because
without a certified reference value that cannot be said from the pairs alone.

**Design.** About 5 % of the samples (1,442 of 28,905 on the default run) are sent in eight umpire
batches `U####`, chosen at random within Cu-grade strata (edges 0.1, 0.3 and 0.6 % Cu, at least 20 per
stratum) so that the check covers low and high grade alike; samples already on the re-assay list are
left out. The umpire has its own bias (+1.5 % Cu, -2 % Au, set in `synth.qaqc.umpire`) and
precision (3.5 % Cu, 5 % Au).

**Statistics** (`domain/umpire.py`; the review is `pgm qaqc`, the chart `umpire_cu_pct.png` and
`umpire_au_ppm.png`, the section "Umpire check" of `qaqc_actions.md`). Per element, from the pairs of
an accepted original and the umpire result (pairs below five detection limits and pairs of a failed
batch are left out):

- the **mean relative difference** `(umpire - original) / mean of the pair`, in percent, with a
  Student-t 95 % interval; a positive value means the umpire reads higher;
- a **reduced major axis** regression of umpire on original (slope, intercept), which treats both
  laboratories as measured with error;
- the **HARD** percentiles (half absolute relative difference) p50, p90 and p95.

**Limits** (`qaqc.umpire_*` in `configs/default.yaml`; assumed alert levels, not a standard):
|bias| at most 5 %, HARD p90 at most 10 %, |slope - 1| at most 0.05, at least 20 pairs.

**Result** (default run):

| Element | Pairs | Mean relative difference (95 % CI) | Metal-weighted | RMA slope | RMA intercept | HARD p50 / p90 / p95 | Verdict |
|---|---:|---|---:|---:|---:|---|---|
| Cu (%) | 1,391 | +1.62 % (+1.44 to +1.81) | +1.57 % | 1.015 | +0.00002 | 1.3 % / 3.1 % / 3.8 % | pass |
| Au (g/t) | 961 | -2.13 % (-2.44 to -1.81) | -2.20 % | 0.975 | +0.00032 | 1.8 % / 4.3 % / 5.3 % | pass |

The bias that was set (+1.5 % Cu, -2 % Au) lies inside both confidence intervals, so the check
recovers it; with about 1,400 and 960 pairs a bias of this size is statistically different from zero
for both elements while staying inside the 5 % limit: the check passes and says so. Au has fewer
pairs because 481 pairs (against 51 for Cu) lie below five detection limits (0.025 g/t) and are left
out. A tested case with a
known bias of 12 % fails the bias limit (`tests/unit/application/test_review_umpire.py`).

**What it does not do.** The umpire never replaces an original in the best value, whatever the
verdict; a failed check is a finding for the laboratory owner. The umpire batches carry no CRMs, so
the second laboratory is not itself controlled, and the alert levels are assumed (TD-034).
