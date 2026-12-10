# Spec 001 — MVP: drillhole-to-resource workflow for a synthetic porphyry Cu-Au deposit

Status: Accepted (2026-12-10) · Owner: Romi Julianto · Target: MVP public on GitHub by 2026-12-14

## 1. Problem and pain points

Exploration and resource teams in Indonesia and the wider region face five recurring problems:

| # | Pain point | Consequence |
|---|---|---|
| P1 | 3D modelling and estimation run in commercial suites (Leapfrog, Surpac, Micromine, Datamine) with costly seats, so regional offices, juniors and students often have none | Models live with one specialist; others cannot inspect or rerun them |
| P2 | Drillhole data sit in spreadsheets; overlapping intervals, missing surveys, collar/assay mismatches and below-detection strings reach the model unchecked | Wrong geology and grades, found late |
| P3 | QA/QC (certified reference materials, blanks, duplicates) is checked ad hoc, if at all | Biased assays enter the estimate |
| P4 | GIS (2D maps, CRS, cartography) and 3D geology work in silos with different coordinate systems (local mine grid vs UTM) | No single source of truth; coordinate errors |
| P5 | GUI-driven workflows are not versioned, tested or reproducible, and results are hard to explain to non-specialists | Slow updates when new holes arrive; low trust |

## 2. Case solved

"Bukit Hijau" is a **fictional** porphyry Cu-Au prospect in a volcanic-arc setting. Every number
comes from a documented synthetic generator. The repository shows, end to end and reproducibly,
how a GIS engineer builds the data foundation and the 3D model a resource geologist needs:

1. A validated drillhole database (collar, survey, assay, lithology, QA/QC) with integrity rules.
2. QA/QC review with industry-standard charts.
3. Desurveyed traces, composites and a 3D implicit geological model (GemPy).
4. Variography and ordinary kriging of Cu and Au in geological domains, validated against the
   **known true grade field** (an advantage only synthetic data gives).
5. A block model, a tonnage-grade report with an illustrative classification, GIS layers in a
   documented CRS chain (local mine grid → WGS 84 / UTM 50S → WGS 84), cartographic maps, and an
   interactive 3D viewer.

## 3. Users

- **HR / hiring manager:** README "60-second summary", skills-to-role mapping, figures, viewer link.
- **Geologist / resource geologist:** `docs/methodology.md`, parameters, validation, limitations.
- **GIS / software engineer:** `docs/architecture.md`, ADRs, tests, CI.

## 4. Scope

In: synthetic generator; public regional data (§6); validation; QA/QC; minimum-curvature desurvey;
compositing and capping; GemPy structural model; gstools variography; local ordinary kriging
(plus nearest-neighbour and inverse-distance for validation); block model; grade-tonnage report;
GeoPackage layers with QML styles; matplotlib cartographic figures; PyVista 3D figures and HTML
viewer; Typer CLI; optional PostGIS adapter (docker compose); GitHub Actions CI and Pages.

Out (MVP): pit optimisation and scheduling (TD-001), conditional simulation, multiple-indicator
kriging, real company data, any compliance claim.

## 5. Geological model of the synthetic deposit

- Host: layered andesitic volcanics and volcaniclastics (two units), gently dipping.
- Intrusion: diorite porphyry stock, steep, elongated ~NW, narrowing upward; mineralised core.
- Late barren dyke cutting the system (dilution, a modelling constraint).
- Weathering profile parallel to topography: leached cap (Cu depleted), oxide, supergene
  enrichment blanket, hypogene below.
- Grade = deterministic trend (distance to stock axis, depth, weathering zone multiplier) times a
  lognormal spatially correlated residual (anisotropic, from a seeded gstools random field).
  Cu 0.1–1.5 % (supergene highest), Au 0.05–1.5 g/t, Cu-Au correlation ≈ 0.7 in the potassic core.
- Detection limits: Cu 0.001 %, Au 0.005 g/t. Mine grid rotated from UTM; RL datum documented.
- Drilling: ~120 diamond holes on a 50–100 m pattern, inclined −55° to −70°, 250–600 m, 2 m samples.
- QA/QC inserts: three CRMs (certified value and SD), blanks, field duplicates, at stated rates.
- Injected defects (each type, count recorded in a manifest): overlapping intervals, gaps,
  `from >= to`, interval beyond hole depth, missing survey, duplicate collar, duplicate sample ID,
  `<0.005`-style strings, `-99` sentinels, a collar elevation outlier, one biased CRM batch, blank
  contamination after a high-grade sample.

## 6. Public data

Regional context only, never presented as the deposit's data. Preferred sources (verify license
and availability at implementation, record in `data/external/SOURCES.md`, fetch with a scripted,
checksummed download; fall back to the next source if one is unavailable):

1. USGS porphyry copper deposits of the world (Singer et al., USGS Open-File Report 2008-1155),
   public domain: global grade-tonnage comparison and SE Asian deposit locations.
2. USGS Mineral Resources Data System (MRDS), public domain: porphyry occurrences in Indonesia.
3. Natural Earth (public domain): coastlines and boundaries for location maps.

Kaggle is not used: its API needs the owner's credential and dataset licenses vary.

## 7. Acceptance criteria

| ID | Criterion (checkable) |
|---|---|
| AC1 | From a clean clone, `uv sync` then `uv run pgm all --config configs/default.yaml` completes on Windows and in CI (ubuntu-latest) and writes every output listed in AC4–AC12; CI job under 20 minutes |
| AC2 | Same seed gives byte-identical synthetic CSVs (hash test); a different seed changes them |
| AC3 | The validator reports every injected defect listed in the manifest (count per type matches) and zero errors on the defect-free dataset; output `validation_report.md` and `issues.csv` |
| AC4 | QA/QC: CRM control charts (±2 SD warning, ±3 SD failure), blank chart with threshold, duplicate scatter and HARD plot; the biased batch and contamination are flagged |
| AC5 | Minimum-curvature desurvey matches a published reference example within 0.01 m |
| AC6 | Compositing conserves metal: length-weighted mean before and after equal within 1e-9; BDL policy (half the detection limit) and capping (documented percentile) tested |
| AC7 | GemPy model: predicted lithology at composite locations agrees with logged lithology for at least 90 % of composites |
| AC8 | Experimental variograms in three directions and fitted models (nugget, sills, ranges, rotation) saved and reported for Cu and Au per domain |
| AC9 | Ordinary kriging within domains; global mean of estimates within 5 % of the declustered composite mean; swath plots in X, Y, Z; RMSE and bias against the true field reported, with kriging RMSE below nearest-neighbour RMSE |
| AC10 | Resource report: tonnes, grade and contained metal by domain, cut-off (Cu 0.2/0.3/0.4 %) and illustrative class (by drill spacing and number of holes), with the synthetic/non-compliance disclaimer; grade-tonnage curve compared with the USGS porphyry dataset |
| AC11 | GeoPackage with collars, 3D traces, composites, block centroids, section lines, grade contours and regional occurrences, each with a declared EPSG code; QML styles; three map figures (location, drill plan, grade section) with scale bar, north arrow, grid, legend and CRS note |
| AC12 | Interactive 3D HTML viewer published on GitHub Pages, and at least four static 3D PNGs in `docs/figures/` |
| AC13 | `ruff` clean, `mypy --strict` on `domain` and `application`, `import-linter` layer contract passes, coverage at least 85 % on `domain` and `application`, CI green |
| AC14 | README: 60-second summary, skills-to-role mapping, key figures, viewer link, how to run, disclaimer; plus `docs/methodology.md`, `docs/data-dictionary.md`, `docs/limitations.md`, ADRs and tech debt |
| AC15 | Public repository `romijulianto/porphyry-geomodel` with description and topics, MIT license for code, data license note, `CITATION.cff`; every commit authored by Romi Julianto with no AI attribution; repository under 50 MB |

## 8. Delivery phases

| Phase | Output | Exit test |
|---|---|---|
| 1 Foundation | Scaffold, tooling, CI, domain model, synthetic generator, validator, QA/QC, desurvey, compositing | AC2–AC6, AC13 partial |
| 2 Geomodel | GemPy adapter, block model, PyVista renderer | AC7, AC12 partial |
| 3 Estimation | Variography, local OK, NN/IDW, validation, classification, report | AC8–AC10 |
| 4 GIS and publish | Public data, CRS chain, GeoPackage, maps, docs, Pages, GitHub | AC1, AC11–AC15 |
