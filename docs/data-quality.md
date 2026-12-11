# Data quality: validation rules and the blind defect test

All data are synthetic and the location is fictional. This page describes what the validator
checks (spec 004, AC61), and how well it finds defects it was not written against (AC62).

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
| batch_au_in_ppb | 3 | 3 | 100 % | `assay_unit_confusion` |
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
limits once converted to the mine grid). A second seed (91) gives the same split: 61 of 87, 0
false positives (367 issues). Measured on the merged phase-3 data (2026-12-11); WS-D measured
57 of 83 on the earlier schema, without the new type.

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
