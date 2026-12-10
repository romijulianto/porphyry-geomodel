# ADR-0015: Curation as a query register and a frozen, versioned modelling extract

Status: Accepted (2026-12-10) · Refines ADR-0003 and the curation rules of spec 002 · Spec 003 AC50, AC52

## Context

The first curation step repaired the data: it trimmed overlapping intervals, closed gaps, replaced
bad values and dropped holes. That is not how a database is managed. A sampled interval is a
physical piece of core with a length and a laboratory ticket: shortening it or interpolating a
value into it creates data that was never measured. Each defect is a question for somebody who
holds the evidence (the surveyor, the laboratory, the logging geologist), and the modelling dataset
must be reproducible: a number in a resource report has to point to a fixed extract.

## Decision

1. **Never change sampled intervals and never interpolate a value.** A gap is kept as a gap, a
   reversed interval has `from` and `to` swapped (same length), and an overlapping or
   out-of-range interval is **held out** of the extract (quarantined), not trimmed; each becomes a
   query. Values that cannot be read
   (sentinel, string) become explicit flags (`cu_flag`, `au_flag`), not invented numbers; a
   below-detection result is stored at half the detection limit and flagged `below_detection`.
2. **Query register.** Every issue is a row in `outputs/curation/queries.csv`
   (`query_id, raised_on, rule, table, hole_id, key, description, owner, status,
   treatment_in_extract`). The owner is a role (`survey`, `laboratory`, `project_geologist`,
   `database_manager`), the status is `open` until the owner answers, and the register states how
   the extract treats the item meanwhile (excluded, flagged, or kept).
3. **Frozen extract.** The modelling dataset (`curated/`) is a dated, versioned extract named
   `BH-extract-<date>-v<n>-<hash>`, with `extract_manifest.json` holding the SHA-256 of every
   table and the counts. The version comes from configuration (`extract_version`), the date from
   the data, so the same inputs give the same extract.
4. **Collar elevation against the DTM**, not against neighbouring collars (`elevation_threshold_m`,
   10 m). With hundreds of metres of relief, neighbours are a poor reference.
5. **Holes without a survey** keep their planned orientation (`plan_azimuth`, `plan_dip`) with
   `survey_confidence = LOW` and a survey `source = planned`. The flag is exposed so estimation
   uses it: blocks within `low_confidence_radius_m` (70 m) of such a hole are capped at INFERRED.
6. **Surpac surfaces.** The text layout the repository previously wrote under the `.dtm`
   extension could not be confirmed from an official source, so no `.dtm` is written. The
   `.str` string file is kept (layout documented publicly, labelled string-style text) and the
   repository's own triangle table is the `.tri` file. Surfaces reach Surpac via DXF or TSurf.

## Consequences

The extract has fewer usable intervals than the old repaired database (an overlap holds out both
intervals until the logging geologist answers), and the validation report lists queries rather
than silent fixes. Two holes stay in the database with low-confidence orientation
instead of being dropped. A re-run with a different `extract_version` produces a new extract and
leaves the old manifest comparable.
