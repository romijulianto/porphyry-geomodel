# ADR-0014: Generator realism: lithology-bound grade, units, logging errors and weathering

Status: Accepted (2026-12-10) · Refines ADR-0003 (synthetic data) · Spec 003 AC45-AC49

## Context

The first generator produced a deposit that was too clean to exercise the workflows built on it:
grade fell smoothly across the stock contact (so contact analysis had nothing to detect), the
logs were a perfect copy of the truth (so model-versus-log agreement measured nothing), one
intrusive unit and one dyke were the whole geology, copper and gold moved together in every
weathering zone, and the supergene blanket and the topography were smoother and shallower than a
wet, rapidly eroding tropical arc allows. A synthetic deposit is only a useful test bench if it
carries the difficulties a real database has, and carries them in a way that can be measured
against a known truth.

## Decision

1. **Lithology-bound grade.** Hypogene grade is bound to the porphyry: it steps down across the
   contact by `contact_step_cu` / `contact_step_au` (0.50 and 0.62 of the inside value), the step is
   a smooth ramp `contact_transition_m` wide (6 m, the core support), and a gradational halo
   (`halo_length_m`, 70 m) decays into the host. Contact behaviour is configuration, so a hard
   contact (step 0) and a gradational one can both be generated and contact analysis can be shown
   to detect each.
2. **Units.** The stock gets a second intrusive phase `PO2` (a late, lower-grade phase that dilutes
   grade: Cu x0.30, Au x0.40), a hydrothermal breccia `BRX` inside the stock (Cu x1.45, Au x1.30)
   and one normal fault (70 degrees, 35 m throw) that offsets the host contact and the dyke (not the
   stock). The
   dyke stays barren. `PO2` and `BRX` are logged, carried to the domains and exported, but
   **GemPy models only the stock, the host contact and the dyke**: both new intrusive bodies are
   labelled `POR` in the model (`MODELLED_AS`), so model-versus-truth agreement counts them as
   correct when the model says `POR`. The fault is **modelled by unfaulting the contact picks,
   interpolating, and refaulting the result** (`FaultSurface`), not as a GemPy fault object.
3. **Imperfect logs, judged against the truth.** Lithology, weathering and alteration are logged on
   a 0.5 m resolution with a configurable misclassification rate that acts within `band_m` (3 m) of
   a contact (20 % lithology, 35 % weathering, 45 % alteration by default). The true logs are kept
   in `truth/true_log.csv`; the model-versus-log agreement is reported against the **logs** (what
   a modeller can measure) and against the **true geology** (what matters), and the AC7 gate
   (>= 0.90) is evaluated on the log-based figure, which is what a modeller can compute without the
   truth.
4. **Alteration zoning.** Downhole alteration is logged as potassic (core) -> phyllic (shell) ->
   argillic (fringe and cap) with a propylitic halo and unaltered rock beyond it.
5. **Weathering.** The oxidation front follows a flatter paleo-water-table surface
   (`water_table_flatness`), not the topography; the supergene blanket is thinner (max 24 m) and
   patchy (`supergene_presence` 0.55, `patch_wavelength` 170 m). Topography carries hundreds of
   metres of relief, and the collar-elevation checks (ADR-0015) compare against the DTM.
6. **Cu and Au decoupled.** In leached and oxide zones copper is mobile (factor 0.25 and 0.70, with
   extra independent scatter `leached_cu_sigma`) while gold is residual (x1.15). The residual
   Cu-Au correlation is a per-zone target in configuration (`rho_*`: hypogene 0.82, supergene 0.55,
   oxide 0.25, leached 0.10). Measured as the correlation of log Cu and log Au in the 10 m true
   field (default configuration): hypogene 0.91, supergene 0.56, oxide 0.21, leached 0.07 (the
   hypogene value is higher than its target because both metals share the spatial trend). The test
   suite checks the ordering and the gaps between zones, and that the field uses the configured
   targets.
7. **Measurements a database holds.** Core recovery and RQD per 3 m run; density (Archimedes, wax
   coated where porous); sequential copper (CuT, CuAS, CuCN) on oxide and supergene samples; Mo and
   S; laboratory method, certificate and dates on every assay; RC pre-collars on 20 % of holes (no
   core above the collar of the diamond tail); core loss in the leached cap producing unsampled
   (`NS`) intervals that carry no grade.

8. **Contact picking ignores log slivers.** Logging errors flip pieces of core next to a contact,
   and every flip would be picked as two contacts. On the default dataset that gave 125 stock, 262
   host and 118 dyke picks (against 45, 94 and 62 with error-free logs) and a modelled stock about
   four times the true area (precision against the true stock 0.30, against 0.74 without logging
   errors). A geologist modelling from logs would not pick a 1 m flip as a contact either, so
   logged runs thinner than `modelling.model.pick_min_run_m` (4 m) are absorbed into their longer
   neighbour before the contacts are picked (`StructuralParams.min_run_m`; the default of the
   domain function stays 0). A real dyke (10-20 m) is unaffected. With the filter the default
   dataset gives 93 host, 45 stock and 62 dyke picks.

## Consequences

The old numbers (counts, correlations, agreement) change, and tests that asserted them were
updated to the new expected values with the reason recorded next to each assertion; no tolerance
was loosened to pass. ci-small keeps its 16 holes: with the sliver filter (decision 8) the model
reaches the AC7 gate there (97.4 %), although its geometry is only 80.9 % accurate against the
truth. Without the filter the same dataset fell far below the gate. Because
`PO2`, `BRX` and the fault are only partly modelled, the model's stock is a single body; the
dilution of `PO2` and the enrichment of `BRX` appear in the data and in the domains, not in the
implicit model. Hypogene-only estimation domains are unchanged in design.
