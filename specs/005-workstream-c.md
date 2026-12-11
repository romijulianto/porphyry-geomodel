# Spec 005, workstream C: variogram axes and classification by range and kriging efficiency

Status: Implemented on the branch (2026-12-11), awaiting integration · Workstream C of the phase-4 iteration (branch `phase4/geostats-class`)
· Integration merges these criteria into spec 005 · Extends specs 001 to 004 (AC1–AC83 still
apply) · Owner: Romi Julianto · Reserved: ADR-0031, ADR-0032, TD-031, TD-032

## 1. Why

The third review found two resource-geology defects that a practitioner checks first:

- **Variogram axes.** The stock Cu model is written with its longest ranges in the column named
  "minor" (84 m and 412 m vertically) and its "major" at 67 m and 103 m along N315, because the
  ranges are listed in the order of the fitting frame (the geological prior N315 / flat), not in
  the order of their length. Two structures carry an infinite range (zonal), which no package
  accepts as typed. A resource geologist cannot type these models into Leapfrog Edge, Datamine or
  Isatis without re-deriving the axes.
- **Classification.** About 98 % of the statement is Indicated at about 90 m drill spacing, while
  the first structure of the stock Cu model has ranges of 25 to 84 m and the kriging efficiency at
  typical positions is about 0.13 (`kna_report.md`). The current rule (three holes within 70 m on
  average and a slope of 0.5) does not read the variogram or the efficiency at all.

Everything stays synthetic and fictional (ADR-0003). No commercial software is used or claimed.

## 2. Acceptance criteria

| AC | Criterion |
|---|---|
| AC94 | **Variogram axes ordered, finite and exportable.** (a) No model that `pgm estimate` writes or kriges with carries an infinite range: a direction without a resolved range (zonal) gets a stated finite cap whose reason is recorded in `docs/methodology.md` Section 7 and ADR-0031, and the fit acceptance treats it as declared, not fitted. (b) Every structure is also written in a principal form: ranges ordered major ≥ semi-major ≥ minor, each with the azimuth and plunge of its axis, and rotation angles that put the major axis on the longest range. (c) A file of the models in a form a resource geologist can type into a package: structure type, sill, the range along each axis and an explicitly stated rotation convention (sense, order of rotations, handedness). Any vendor convention named in it is checked against official documentation, with URL and retrieval date; a package whose convention could not be verified is described generically and marked unverified. (d) A test fails if any exported structure is not ordered or not finite, and a test checks that each exported form reproduces the covariance the estimate uses. (e) The estimate is re-run and the change in the variogram table, the statement and the validation is reported. |
| AC95 | **Classification by range and kriging efficiency.** (a) The rule: **Indicated** needs at least two holes in the neighbourhood, the nearest composite inside the first-structure range ellipsoid of the domain's Cu model (two thirds of the ranges for a single-structure model), and a Cu kriging efficiency and slope of regression at or above stated values; **Inferred** is every other estimated block with at least two holes and a composite within a stated maximum distance; anything else is Unclassified. (b) The ADR-0026 stock-support rule, the low-confidence cap and the class smoothing are kept. (c) The thresholds are chosen from the variogram and the kriging neighbourhood analysis, and the reasoning is written down; the true field is used only afterwards, to report the bias per class. (d) The new Indicated / Inferred split, the grade per class and the bias per class against the truth (all domains and the stock) are published in the resource and validation reports and in `docs/methodology.md`. (e) The rule is test-first, on a small grid with known kriging efficiency, distance and hole count. |
| AC96 | **Documents.** `docs/methodology.md` Sections 7 and 9 describe the axis convention, the zonal cap, the export and the new rule with its numbers; ADR-0031 records the axis convention and the classification rule; `docs/limitations.md` and `docs/tech-debt.md` (TD-031, TD-032 if needed) carry what stays open; the README rows for the statement and classification are refreshed (one line each; integration may refresh them again). Accepted ADRs from earlier phases are not edited. Every resource statement keeps its labels: synthetic data, illustrative, not JORC 2012 or KCMI 2017 compliant, no Competent Person. |

## 3. Out of scope

Locally varying anisotropy (TD-022), a trend model for the halo or the deep stock (TD-006,
TD-023), conditional simulation (TD-002), a Measured class, and any check inside licensed Leapfrog
Edge, Datamine or Isatis (no licence; the export is checked against documentation and by
reproducing the covariance, not in the packages).
