# ADR-0031: The normalised assay store and the best-value rule

Status: Accepted (2026-12-11) · Spec 005 workstream D, AC97 to AC99 · Refines ADR-0016 (acting
QA/QC), ADR-0015 (curation register) and ADR-0018 (database) · Records TD-033 and TD-034

## Context

Until now the database held one assay row per sample: one Cu, one Au, one batch, one certificate.
That cannot represent what a real laboratory database holds, and it hid three decisions:

1. **A re-assay has nowhere to live.** QA/QC asked for 52 re-assays on the default run, but the
   generator returned none, so the failed batch could only be quarantined. The request list led to
   nothing.
2. **An umpire check has nowhere to live.** A second laboratory re-analysing a share of the pulps is
   the standard test for a bias in the routine laboratory; one row per sample cannot hold two
   laboratories' answers.
3. **"Which value does the estimate use?" was implicit.** With several results per sample the choice
   is a rule, and it must be one rule stated once, tested, and the same in Python and in the
   database.

## Decision

1. **Three tables replace the raw `assay` table.**
   - `sample`: one row per physical sample interval (`sample_id`, `hole_id`, `from_m`, `to_m`,
     `sample_status`).
   - `dispatch`: a sample sent to a laboratory batch (key `sample_id`, `batch_id`; laboratory,
     method, dispatch date). A sample has one dispatch per batch it was sent to.
   - `result`: one row per analysis of one element (key `result_id`; sample, element, value as
     delivered, unit, detection limit, method, batch, certificate, `result_type`, received and
     reported dates). `result_type` is `original`, `reassay`, `umpire` or `duplicate` (a code list).
   A result belongs to a dispatch (a composite foreign key), and a sample has at most one
   `original` result per element. QC inserts (CRM, blank, field/coarse/pulp duplicates) stay in the
   `qc` table (TD-033).
2. **The priority rule is one pure function** (`domain/assay_store.best_values`), stated in
   `PRIORITY_RULE` and repeated in SQL as `v_best_value`:
   1. an accepted re-assay (a usable value: flag `ok` or `below_detection`) beats the original; of
      several, the latest reported one (`result_id` breaks a tie);
   2. otherwise the original, when its value is usable;
   3. otherwise no value, and the sample keeps the flag of its original (quarantined, sentinel,
      missing);
   4. an umpire or a duplicate result is a check and is never chosen.
   The rule names are `accepted_reassay`, `original` and `no_usable_result`.
3. **An umpire result never replaces an original.** Two laboratories that disagree is a finding to
   put to a person, not an input to arbitrate silently: which one is right is a decision that needs
   a reference material or a third laboratory. If a project wants an arbitration rule, it is a new
   ADR.
4. **Domain objects keep the flat view.** `Assay` stays one row per sample and is the best-value
   view of the store: a raw database carries the originals, a curated database carries the best
   values, with `cu_result_id`, `au_result_id`, `cu_source` and `au_source` pointing back into the
   store. Compositing, estimation and the exchange formats therefore read the same objects as before.
   `DrillholeDatabase` gains `samples`, `dispatches` and `results`, empty for a flat delivery.
5. **The generator writes the store.** It still builds a flat per-sample delivery (so the defect
   injector is unchanged) and normalises it into the three tables:
   - the **re-assay set is the QA/QC re-assay request list**, computed with the same domain
     functions the review uses, so the generator returns a re-assay for every request and for no
     other sample; the re-assay value is the clean (pre-bias) value times a lognormal error
     (sd 3 %), in new batches `R####` (each with two CRM inserts) at the routine laboratory;
   - **umpire**: about 5 % of the pulps, stratified by Cu grade with a minimum per stratum, go to a
     second laboratory (`UMP`) with its own small bias and precision;
   - the routine laboratory repeats 2 % of the samples (`duplicate` results).
6. **Curation applies the rule.** Re-assay results are treated like the originals (below detection
   to half the limit, sentinels to missing, a re-assay batch that itself fails its CRM control is
   quarantined). A failed batch or blank-adjacent sample that has an accepted re-assay is no longer
   quarantined: its value is the re-assay. The effect on every sample that changes value is written
   to `reassay_effect.csv` and the curation report. The curated extract carries `sample.csv`,
   `dispatch.csv`, `result.csv`, `best_value.csv` and the flat `assay.csv`.
7. **The umpire check is analysed** (`domain/umpire.py`): the mean relative difference with a
   Student-t 95 % interval, a reduced major axis regression of umpire on original, and the HARD
   percentiles, judged against stated limits (bias 5 %, HARD p90 10 %, slope within 0.05 of 1).
   Originals of a failed batch are left out.
8. **GeoPackage and PostGIS.** The GeoPackage publishes `dh_sample_tbl`, `dh_dispatch_tbl` and
   `dh_result_tbl`, and `dh_assay_tbl` stays as the flat best-value export (with the source of each
   value) for GIS clients. PostGIS holds the three store tables with primary keys, foreign keys,
   CHECK lists and the exclusion constraint on sample intervals, the views `v_best_value` and the
   wide `v_assay`, and does not load `dh_assay_tbl` (it is on the skip list with that reason).
   `dh_seqcu_tbl` and `dh_multielement_tbl` refer to `dh_sample_tbl`.

## Alternatives considered

- **Keep one wide assay row and add re-assay columns** (`cu_reassay`, `au_umpire`...). Simple, but
  it cannot hold a second re-assay, an umpire batch with its own laboratory, or a repeat, and each
  new kind of result is a new column. The three-table form is the shape laboratory systems export.
- **Store only the best value and keep the others outside the database.** The estimate would no
  longer be traceable to the result it used, and the PostGIS view that tests the rule would have
  nothing to test.
- **Let the umpire result replace the original when the two differ.** Rejected (decision 3).
- **Put the QC inserts in `result` as well.** Correct in the end state and recorded as TD-033; it
  changes the QA/QC review, the SQL functions and the blind-defect injector, and no result of this
  work depends on it.

## Consequences

- The raw directory no longer has `assay.csv`; it has `sample.csv`, `dispatch.csv` and `result.csv`
  (`data/raw` was regenerated, in its own commit). The CSV repository still reads a flat `assay.csv`
  (an old delivery or a hand-made one); such a database has no store tables, and the GeoPackage
  then publishes only the sample table, built from the assay intervals.
- For a sample with no re-assay the best value is its original, so compositing and estimation get
  the same values as before (tested). Where a re-assay is accepted the value changes; the size is
  measured and reported in `docs/data-quality.md`.
- The validator checks the store: a result without a dispatch, a dispatch without a sample, an
  element and unit that do not belong together, a re-assay or umpire result without an original.
- The live PostGIS job loads the new tables, compares `v_best_value` with `best_values()` on the
  loaded results (exact set of chosen result ids, values within 1e-9) and on constructed samples
  that cover each branch of the rule, and exercises the new constraints.
- The laboratory error model is simple and the umpire limits are assumed (TD-034).
