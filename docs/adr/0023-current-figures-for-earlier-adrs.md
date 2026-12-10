# ADR-0023: Current figures for ADR-0010 and ADR-0013, and where the living numbers are

Status: Accepted (2026-12-11) · Spec 004 AC76 · Supersedes the **figures** of ADR-0010 and
ADR-0013 (their decisions stand), and records the moved figures of ADR-0007, ADR-0008, ADR-0009
and ADR-0017

## Context

Accepted ADRs are not edited. ADR-0010 and ADR-0013 quote results of the run that was current when
they were written: a pit shell of about 710 Mt with 180 Mt reported, a targeting AUC of 0.982, a
permit of 484.10 ha. Later work moved every one of them (realistic data, sub-blocks, the RPEEE
statement on NSR, sequential-copper recoveries, the below-data limit). A reader who opens those
ADRs sees numbers that no run produces. The estimation ADRs carry the same problem in their
consequences.

Two ways out were considered: re-quote every number in a new ADR after each change, or stop
treating an ADR as the place where a result lives. The first makes each later change a chain of
superseding ADRs; the second keeps the ADR on what was decided and why.

## Decision

1. **The decisions of ADR-0010 and ADR-0013 stand. Their figures are superseded** by the table
   below, which also points to where each figure lives.
2. **From now on an ADR quotes a result as an illustration "at the time of writing" and names the
   output that holds the living value.** The current numbers are in the generated reports, the
   README and `docs/methodology.md`, and all of them come from one run of `configs/default.yaml`
   (spec 004 AC76: the hosted site is built from that run too).

### ADR-0010 and ADR-0013 (integrated default run of 2026-12-11)

| ADR | Figure as written | Current | Where it lives |
|---|---|---|---|
| 0010 | Pit cells of 30 x 30 x 10 m, "the estimation parent" | Pit cells stay 30 x 30 x 10 m (`estimation.resource.pit.cell_m`); the estimation parent is 20 x 20 x 10 m, chosen by the neighbourhood analysis | `kna_report.md`; methodology Section 7 |
| 0010 | Flotation recovery per metallurgical domain: hypogene Cu 88 %, Au 70 %; supergene Cu 80 %, Au 60 % | Recovery per block from sequential copper: residual (primary) Cu 88 %, cyanide-soluble (secondary) Cu 80 %, acid-soluble Cu 0 %; Au 70 % primary, 60 % secondary; the hypogene is assumed primary sulphide (spec 004 AC72) | `resource_report.md` Section 1.1; methodology Section 9 |
| 0010 | Shell about 710 Mt in the ground, about 180 Mt reported at 0.26 % Cu and 0.22 g/t Au, strip ratio about 2.9 | 330 Mt in the ground, 57 Mt reported at 0.25 % Cu and 0.25 g/t Au, strip ratio 4.7, undiscounted value US$500 M (integrated run, with the intercept-support rule of ADR-0026) | `resource_report.md` Section 1 |
| 0010 | Max-flow solve on about 140,000 cells takes seconds | 21,433 cells in the shell; the whole report step, solve included, takes about 15 s on a laptop | `pgm report` log |
| 0013 | Targeting AUC 0.982, 0.978 without the contact layer | 0.983 over 2,308 cells (seeded bootstrap 95 % interval 0.977 to 0.988 by cells), 0.982 without the contact layer | `outputs/targets/targeting_report.md` |
| 0013 | Contact layer +0.003 AUC, alone 0.986; dyke-trend layer lowers the AUC (0.984 without it) | Contact layer +0.001, alone 0.986 (correlation +0.90 with the geochemical layer); the ablation now covers geochemistry, magnetics, contact and structure (AUC without each 0.984, 0.978, 0.982, 0.986) and lists no dyke-trend layer | the layer ablation table of the same report |
| 0013 | Permit area 484.10 ha (geodesic) | 484.10 ha, unchanged | `outputs/permit/permit_vertices.md` |

The targeting figures moved again with the WMM-driven magnetics and the soil-only geochemistry of
spec 004 (ADR-0020, ADR-0025); the pointer, not the number, is the reference.

### Estimation ADRs whose example figures moved (decisions unchanged)

| ADR | Figure as written | Current | Where it lives |
|---|---|---|---|
| 0007 | OK within 1.6 % of NN in every domain and element; stock precision 0.77 | Within 4.4 % in the four main domains (POR_HYP, HALO_PROX, HALO_HYP, SUPERGENE); stock precision 0.75 | `validation_report.md` Section 1; `model_validation.json` |
| 0008 | All ten fits pass; nugget 0.017 to 0.089 of the variance | Twelve models; three that estimate (stock Cu and Au, proximal Cu) fail the range-bound criterion (ADR-0022); nugget 0.12 to 0.90 of the variance after the realistic nugget (spec 004 AC75) | `variogram_models.csv` |
| 0009 | Parent 30 x 30 x 10 m (efficiency 0.847), 8 to 16 composites, 4 x 4 x 2 discretisation; soft stock contact with 36 m sharing | Parent 20 x 20 x 10 m (efficiency 0.578 at well-informed, 0.125 at typical positions), 8 to 24 composites with at least two holes, 5 x 5 x 2; stock / proximal contact hard, proximal / distal soft with 28 m sharing | `kna_report.md`, `contact_report.md`, `halo_contact_report.md` |
| 0017 | Supergene misses the mean gate (-6.2 % Cu, -7.2 % Au), 87 composites; stock contact step -0.111 % Cu, 39 % of -0.284 | Supergene passes (-1.4 %, -1.2 %), 86 composites (TD-017 kept as a watch item); stock / proximal step -0.113 % Cu, 41 % of -0.274 | `validation_report.md`, `contact_report.md` |

## Consequences

- ADR-0010 and ADR-0013 are read with this ADR beside them; their decisions are unchanged.
- An ADR no longer needs superseding because a rerun moved a number; it needs superseding when a
  decision changes. ADR-0022 and ADR-0024 already follow this: their figures are dated and point
  to `orientation_test.md` and `fault_sensitivity.md`.
- A figure that matters to a reader (statement, gates, headline metrics) is checked against the
  generated reports at integration, not against an ADR.
