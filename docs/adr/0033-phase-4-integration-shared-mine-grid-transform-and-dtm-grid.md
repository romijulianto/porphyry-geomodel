# ADR-0033: Phase-4 integration: one mine-grid transform and DTM grid, contiguous ADR numbers, and the current figures of ADR-0027 to ADR-0032

Status: Accepted (2026-12-11) · Spec 005 AC92 · Refines ADR-0027 (constraint polygons), ADR-0028
(DTM grid) and ADR-0029 (constraint and DTM export) · Follows the pattern of ADR-0023 and ADR-0026
for figures

## Context

The five phase-4 workstreams branched from `main` at 3857bf9 and passed their gates alone:
topography and the constrained pit shell (A, ADR-0027 and ADR-0028), mine-grid deliverables and
the site claims (B, ADR-0029), variogram axes and classification (C, ADR-0030), the assay store
(D, ADR-0031) and cartography (E, ADR-0032). Merging them exposed four things that no single
branch could see:

1. **Two implementations of one step.** A brings the permit, protection-forest, river-buffer and
   neighbouring-IUP polygons from UTM into the mine grid to rasterise them on the pit grid; B brings
   the same layers into the mine grid to export them. Each had its own function, and each sampled
   the DTM on a grid class of its own (A's `TopographyGrid` for the model's ground, B's `DtmGrid`
   for the export), with its own spacing setting. The river buffer was selected by a hard-coded code
   in A and by a setting in B. Nothing guaranteed that the polygons that limit the shell are the
   polygons a mine geologist receives, or that the exported terrain is the model's ground.
2. **ADR numbers with gaps.** The branches reserved numbers in pairs and left 0030, 0032, 0034 and
   0036 unused.
3. **Figures measured on partial runs.** Each workstream ADR quotes the default run of its own
   branch: A without the re-assays of D and the classification of C, C on the collar-spline ground
   and the unconstrained shell, B and D on the phase-3 model. The integrated run moves most of them.
4. **A breaking settings change.** C replaced the spacing keys of the classification
   (`indicated_max_distance_m`, `inferred_max_distance_m`, `measured_max_distance_m`; the settings
   refuse unknown keys), and one test of A still used them.

## Decision

1. **One function takes a surface ring into the mine grid.**
   `domain.constraint_layers.ring_to_mine_grid` (`MineGridTransform.from_utm` on the ring) is called
   by the pit-shell constraints (`infrastructure/pit_shells.ring_to_mine`) and by the constraint
   export. A test publishes the permit and overlay layers as the pipeline does and checks that every
   ring that constrains the shell is one exported feature, vertex for vertex, within the 0.1 mm the
   GeoPackage stores.
2. **One grid class and one lattice for the DTM.** The export samples
   `domain.topography.TopographyGrid`, the class the geological model reads its ground from, at the
   model's spacing (`gis.mine_grid.dtm_spacing_m` now defaults to null, meaning
   `modelling.model.dtm_spacing_m`) and on the same lattice, so where the two extents overlap the
   exported nodes are the model's ground (tested). `DtmGrid` is removed.
3. **The constraint layers are draped on the exported grid.** `pgm minegrid` exports the DTM first
   and takes the Z of every constraint vertex from that grid (bilinear), so the polylines lie on the
   terrain the user receives (the end-to-end test checks it against the ASCII grid read back).
4. **One setting names the river buffer.** The pit constraint `river_buffer` reads
   `gis.mine_grid.river_buffer_codes`, the list the export uses; an empty list empties the
   constraint (tested).
5. **ADR numbers are contiguous.** None of the phase-4 ADRs had reached `main`, so they are
   renumbered: ADR-0031 (C) becomes ADR-0030, ADR-0033 (D) becomes ADR-0031, ADR-0035 (E) becomes
   ADR-0032, and every cross-reference follows. TD numbers (TD-027 to TD-036) were already
   contiguous and are unchanged.
6. **Figures.** The workstream ADRs keep the figures of their own runs, as written (ADR-0023).
   The current figures are below; the living values are in the generated reports and
   `docs/methodology.md`, all from one run of `configs/default.yaml` on this branch.
7. **The removed classification keys stay removed.** The fabricated-deposit test of A uses C's
   keys (`indicated_min_efficiency`, `inferred_max_nearest_m`) and keeps its empty constraint list.

### Figures of ADR-0027 to ADR-0032 and one of ADR-0022 (integrated default run of 2026-12-11)

| ADR | Figure as written | Current | Where it lives |
|---|---|---|---|
| 0022 | Distal halo (HALO_HYP) oriented by the fan 150 / 30 / 90, 1.4 % below the geological RMSE | Geological N315 (315 / 0 / 0): the fan, now 150 / 45 / 75, is 0.7 % better, below the 1 % rule; Cu ranges 153 / 139 / 110 m | `orientation_test.md`, `variogram_models.csv`; methodology Section 7 |
| 0027 | River buffer alone removes 29 Mt of the 60 Mt reported (79 kt Cu, 250 koz Au, US$270 M) | 28 Mt of 59 Mt (78 kt Cu, 240 koz Au, US$280 M); still the only constraint that binds; 187 forbidden columns, unchanged | `resource_report.md` Section 1.3, `pit_constraint_losses.csv` |
| 0027 | Statement 31 Mt at 0.22 % Cu and 0.23 g/t Au (67 kt Cu, 224 koz Au) in a shell of 140 Mt in the ground (strip ratio 3.7) | 31 Mt at 0.22 % Cu and 0.23 g/t Au (68 kt Cu, 227 koz Au) in 150 Mt (strip ratio 3.9, 502 plan columns); with the classes of ADR-0030: Indicated 28 Mt at 0.21 % Cu, Inferred 2.8 Mt at 0.36 % Cu | `resource_report.md` Section 1, `pit_shells.csv` |
| 0028 | Topography RMSE 0.60 m (from 24.1 m); collars +0.05 m mean, 0.78 m RMS, 1.84 m largest; lithology 97.27 % (logs), 98.33 % (truth), 96.51 % (held out); stock F1 0.849 | Unchanged | `model_report.md` |
| 0028 | 12 volcaniclastic composites predicted as air | 13 composites above the modelled ground (12 volcaniclastic, 1 dyke) | `model_report.md`, confusion |
| 0028 | On the DTM ground, before any constraint: 60 Mt at 0.25 % Cu (146 kt Cu, 471 koz Au) from 340 Mt (strip ratio 4.6) | 59 Mt at 0.25 % Cu (146 kt Cu, 470 koz Au) from 340 Mt (strip ratio 4.7, 817 columns): the shell takes unclassified material as waste, and the classes of ADR-0030 leave 122 Mt unclassified where the spacing rule left 37 Mt | `pit_shells.csv`; `resource_report.md` Section 4 |
| 0029 | DTM TIN at most 1.6 m from the grid nodes (ci-small run) | 1.62 m, RMS 0.48 m, on the default run (12,864 of 203,073 nodes); constraint layers read back within 6.5e-7 m (text formats) and 0 m (DXF, OMF) | `mine_grid_report.md`, `interop/dtm/dtm.json` |
| 0029 | 53 of 53 injected defects of 13 types found by their rules; blind set 61 of 87 (70 %), 0 false positives | Unchanged | site home page; `blind_recall.json` |
| 0030 | Classes over every estimated block: Indicated 460 Mt, Inferred 481 Mt, Unclassified 125 Mt; stock 32 / 33 / 36 % | 466, 469 and 122 Mt; stock 32 / 33 / 36 %, unchanged | `resource_report.md` Section 4; block CSV |
| 0030 | Statement (unconstrained shell, collar ground): Indicated 48 Mt at 0.23 % Cu, Inferred 9.1 Mt at 0.36 % Cu, total 57 Mt; Indicated 84 % of the tonnes | Constrained shell (ADR-0027) on the DTM ground: Indicated 28 Mt at 0.21 % Cu, Inferred 2.8 Mt at 0.36 % Cu, total 31 Mt; Indicated 91 % | `resource_report.md` Section 1 |
| 0030 | Inferred 99 % stock, mean Cu kriging efficiency 0.14 | 100 % stock, efficiency 0.13 (Indicated 0.60), nearest composite 28 m (Indicated 23 m): Inferred still grades above Indicated, for the reason the ADR gives | `resource_report.md` Section 1.2 |
| 0030 | Bias against the truth: Cu all domains Indicated +3 %, Inferred +4 %; stock +2 %, +7 %; Au stock +2.8 %, +9.9 % | Cu unchanged; Au stock +2.8 % and +9.8 % | `validation_report.md` Section 2.1 |
| 0031 | 52 re-assays requested on the default run | 52 requested and returned; umpire Cu +1.6 % [+1.4, +1.8], Au -2.1 % [-2.4, -1.8], RMA slopes 1.015 and 0.975, HARD p90 3.1 % and 4.3 %: inside the assumed limits | `qaqc_summary.json`, `qaqc_actions.md` |
| 0032 | Permit sheet PDF 174 kB, preview 117 kB, full-size PNG 647 kB; QGIS `permit_a3.pdf` 48 kB, preview 383 kB | 177, 132 and 726 kB; 52 and 451 kB: the sheet and the QGIS layout now draw both pit-shell outlines with their legend entries | `docs/figures/`, `gis/qgis/renders/` |

Other figures that the integrated run moved slightly (composites used 13,838 against 13,818 on the spec-004 run, the
supergene mean gate -1.7 % Cu against -1.4 %, the kriging efficiency of the chosen parent 0.579
against 0.578) are in the methodology, which is the living record.

## Consequences

- A change to the transform, the river-buffer codes or the DTM spacing now moves the shell and the
  deliverables together; the alignment tests fail if they drift apart.
- The exported DTM is the model's ground only where the model extent reaches; beyond it (the
  permit and overlay margins) it is the same terrain sampled on the same lattice.
- Draping on the 10 m grid rather than on the terrain function changes the Z of a constraint
  vertex by at most what bilinear interpolation leaves out between nodes (centimetres on the
  synthetic terrain).
- Results are quoted at the time of writing; the living numbers are in the generated reports.
