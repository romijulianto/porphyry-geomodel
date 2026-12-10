# ADR-0016: Acting QA/QC and the failed-batch policy

Status: Accepted (2026-12-10) · Refines the QA/QC review of spec 002 · Spec 003 AC51

## Context

QA/QC reporting that only draws charts does not protect the resource. A failed standard or a
contaminated blank is a statement about every sample processed with it, and the review must turn
into actions: which samples are in doubt, what must be re-assayed, and what the failure is worth in
metal. In the generator, laboratory bias was applied to the QC samples only, which made the QC
alarm independent of the routine data it was meant to protect, and QC samples were numbered in a
separate block that identified them to the laboratory.

## Decision

1. **Generator.** Laboratory bias in a batch applies to the **whole batch**, routine samples
   included. QC inserts are numbered **blind**, inside the same ticket-book sequence as the routine
   samples. Three duplicate types are generated (field, coarse reject, pulp) with their own
   scatter.
2. **Duplicate limits.** HARD (half absolute relative difference, 90th percentile) must stay below
   0.20 for field, 0.10 for coarse and 0.05 for pulp duplicates, per type.
3. **Failed batch.** A batch with a CRM result beyond 3 SD (`fail_sd`), or the second of two consecutive
   warnings (beyond `warn_sd`, 2 SD) on the same side, is failed: its routine samples are flagged `failed_batch`, a re-assay request
   list is written (`reassay_requests.csv`) and an impact analysis (`batch_impact.csv`: samples,
   metres, holes, mean grade with and without the batch, CRM bias, metal over- or understated).
4. **Contaminated blank.** A blank above `blank_multiplier` x detection limit triggers a check of
   the `adjacent_samples` (2) routine samples either side, flagged `blank_adjacent`.
5. **Charts and detection.** A moving-average bias chart per CRM (window 5) shows drift that single
   points hide; a CRM insert whose result lies beyond `mislabel_sd` (3 SD) of its own certified value but within
   that distance of another CRM's certified value is reported as a mislabel of that CRM.
6. **Policy for failed-batch assays in the modelling extract: `QUARANTINE` (default).** The
   failed batch's Cu and Au values are held out of the extract (flag `quarantined`, interval and
   sample id kept) until the re-assay returns. `INCLUDE_FLAGGED` keeps the values, flagged
   `failed_batch`, and is available as `qaqc.failed_batch_policy` for a documented risk decision.

## Consequences

Quarantine removes real grade information at the cost of coverage; the impact analysis states how
much (metres, holes, share of metres) so the decision can be reviewed. A failed batch is quarantined whatever the size of its bias: judging an acceptable bias belongs
to the Qualified Person, not to the code. A
blank-adjacent flag is a precaution and clears when the re-assay confirms the sample.
