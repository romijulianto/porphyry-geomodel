# Spec 005, workstream D: normalised assay store, umpire checks, documents and PostGIS

Status: Implemented (2026-12-11; CI result below) · Branch `phase4/assay-store` · Fragment of spec 005
(`specs/005-third-review-remediation.md`, written by workstream A); integration merges the three
criteria below into it · Extends specs 001 to 004 · Owner: Romi Julianto

## 1. Why

The assay table holds one result per sample. A drillhole database does not: the same physical
sample can be assayed again after a failed batch or a contaminated blank, a second laboratory
checks a share of the pulps, and the laboratory repeats some of its own analyses. Today the 52
re-assay requests that QA/QC raises on the default run have nowhere to go, and an umpire check
cannot be stored at all. The result is a database that can say what QA/QC found but not what was
done about it, and a modelling extract that quarantines 40 samples with no way to take them back.

Everything stays synthetic and fictional (ADR-0003). No commercial software is used or claimed.

## 2. Scope

Inside: the raw assay tables, the generator that writes them, the domain model and repository that
read them, curation, QA/QC, the GeoPackage layers and standards, the PostGIS schema and its live
test, and the documents of the database. Outside: compositing and estimation (they must receive
the same best values as before for samples without a re-assay), topography, interoperability,
geostatistics and cartography (workstreams A, B, C, E).

## 3. Acceptance criteria

| AC | Criterion |
|---|---|
| AC97 | **Normalised assay store.** (a) The raw `assay` table is replaced by three tables: `sample` (one row per physical sample interval), `dispatch` (sample to laboratory batch, with laboratory, method and dispatch date) and `result` (one row per analysis: element, value as delivered, unit, detection limit, method, batch, certificate, result type, received and reported dates). Result types are `original`, `reassay`, `umpire` and `duplicate`. (b) A documented **priority rule** picks the best value per sample and element: an accepted re-assay beats the original, an umpire or duplicate result is never chosen, a quarantined, sentinel or missing result is never chosen. It is one pure function in the domain, and `v_best_value` in PostGIS states the same rule. (c) **Same values downstream:** a test shows that compositing receives the same assay values as before for every sample without a re-assay. (d) **Re-assays:** the generator writes a re-assay result for every sample on the QA/QC re-assay request list and for no other, with values within the laboratory's precision (pulp HARD p90 within the pulp limit); the best-value rule uses them; the number of samples that change value and by how much is measured and written to `outputs/curation/reassay_effect.csv` and the curation report. (e) The domain model, repository, curation, QA/QC, GeoPackage layers (`dh_sample_tbl`, `dh_dispatch_tbl`, `dh_result_tbl`; `dh_assay_tbl` stays as the flat best-value export with the source of each value) and standards all follow the model. (f) PostGIS has the three tables with primary keys, foreign keys, CHECK constraints and an exclusion constraint on sample intervals, the `v_best_value` view and a wide `v_assay` view; the constraint-parity test covers the new tables. (g) The validator checks the store: a result without a dispatch, a dispatch without a sample, an element or unit mismatch, a re-assay or umpire result without an original. |
| AC98 | **Umpire checks.** (a) The generator sends a stated fraction of pulps (default 5 %), stratified by Cu grade, to a second laboratory with its own small bias and precision (configuration keys, with the values stated); samples already on the re-assay list are not sent. (b) An umpire analysis reports, per element: the paired count, the mean bias with its 95 % confidence interval (Student t), a reduced-major-axis regression (slope and intercept with their intervals), the HARD percentiles (p50, p90, p95), and a pass or fail against stated limits (bias, HARD p90, RMA slope). Pairs use accepted originals only (failed-batch originals are excluded and counted). (c) It is tested on seeded pairs whose bias and precision are known: the interval contains the true bias, the slope matches, a biased set fails, an unbiased one passes. (d) A chart per element and a short section in the QA/QC report show the result. (e) An umpire result never replaces an original in the best value; the rule is stated and tested, and no override rule exists (adding one needs an ADR). |
| AC99 | **Documents and PostGIS.** (a) The data dictionary, data standards, data quality document, methodology data section, limitations and tech-debt are updated; TD-033 and TD-034 are recorded. (b) ADR-0031 records the normalised model and the priority rule. (c) The README says: "sample / dispatch / result with a best-value rule; umpire checks". (d) The live PostGIS job loads the new tables and tests the `v_best_value` view against the Python result (exact set of chosen result ids, values within 1e-9), and the new constraints are exercised. (e) The CI run on the branch is green, including `postgis`. |

## 4. Design in brief

Detail and trade-offs are in ADR-0031. Keys:

- `sample (sample_id PK, hole_id, from_m, to_m, sample_status)`; sample intervals of a hole do not
  overlap.
- `dispatch (sample_id, batch_id) PK, laboratory, lab_method, dispatched_on`; a sample can be sent
  more than once (routine, re-assay, umpire), each to a different batch.
- `result (result_id PK, sample_id, batch_id, element, value, unit, detection_limit, method,
  certificate_no, result_type, received_on, reported_on)`; `(sample_id, batch_id)` references
  `dispatch`; a sample has at most one `original` result per element.
- Priority (highest first): accepted re-assay, latest reported; then the original. Umpire and
  duplicate results are for checks, never for estimation. A result is accepted when its value is
  usable (`ok` or `below_detection`) and its batch is not quarantined by the failed-batch policy.
- QC inserts (CRMs, blanks, field, coarse and pulp duplicates) stay in `qc` (TD-033).

## 5. Out of scope

Real data; changing compositing or estimation; replacing the `qc` table; an arbitration rule for
umpire disagreement; laboratory information system formats.

## 6. Status at implementation

| AC | Status | Evidence |
|---|---|---|
| AC97 | Done | `domain/assay_store.py` (rule and view), `infrastructure/synthetic/assay_store.py` (generator), `domain/store_curation.py`, `application/validation/store_rules.py`; `tests/unit/domain/test_assay_store.py`, `tests/integration/test_assay_store.py` (same best values and composites for samples without a re-assay; the re-assay set equals the QA/QC request list). Default run: 52 samples take a re-assay value (104 values), mean change -8.0 % Cu and -6.5 % Au, 30 composites in 5 holes change |
| AC98 | Done | `domain/umpire.py`, `application/review_qaqc.py`, `infrastructure/qaqc_charts.py`; `tests/unit/domain/test_umpire.py`, `tests/unit/application/test_review_umpire.py` (seeded known bias). Default run: Cu +1.62 % (+1.44 to +1.81), Au -2.13 % (-2.44 to -1.81), pass |
| AC99 | Done | Documents, ADR-0031, TD-033, TD-034, README line; `tests/integration/gis/test_postgis.py` (live, CI only): loads the tables, compares `v_best_value` with `best_values()`, exercises the constraints |

Deviations from the design in Section 4: the `result` key columns are as written, plus `value_flag`
and `qc_status` in the curated extract and the PostGIS table (a treated value has no place for its
flag otherwise); the `v_best_value` values are compared after the `numeric(10, 5)` rounding of the
table, within 1e-9 of the Python rule applied to the stored values, and within 6e-6 of the values
the pipeline published.
