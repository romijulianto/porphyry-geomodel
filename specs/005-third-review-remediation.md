# Spec 005: Third remediation iteration (phase 4)

Status: Accepted (2026-12-11) · Extends specs 001 to 004 (AC1–AC83 still apply) · Owner: Romi Julianto

## 1. Why

AC83 asked for a blind re-review after phase 3. The third independent AI reviewer rated the
repository **7/10** as evidence for a GIS Senior Engineer role, with a weighted rubric total of
**7.9**. That is still below the 8.5 target, so one more iteration addresses the gaps the reviewer
named.

The two gaps closest to the role are:

- **The 3D topography is interpolated from the collars while a DTM exists.** The project already
  checks every collar elevation against a DTM, yet the geological model draws its ground surface by
  interpolating 120 collar elevations, with a 24.1 m RMSE against the true ground. Air and rock are
  split on that surface, so every block, the pit shell and the statement inherit the error.
- **The RPEEE pit shell ignores the repository's own GIS constraints.** The permit, a protection
  forest where open-pit mining is prohibited, a river buffer and a neighbouring permit are modelled,
  measured in hectares and drawn on the A3 sheet, but the pit shell that limits the statement
  never sees them.

The other gaps concern interoperability in the mine grid and the site's defect claim (workstream B).

The target is still a blind re-review score of at least 8.5/10, measured, not asserted. Everything
stays synthetic and fictional (ADR-0003). No commercial software is used or claimed, and no new
runtime or development dependency is added without the owner's confirmation.

## 2. Workstreams

Two workstreams run in parallel on separate branches from `main` (3857bf9). Integration merges them,
regenerates every committed artefact and updates the shared documents.

| WS | Branch | Scope | ADRs reserved | TDs reserved |
|---|---|---|---|---|
| A | `phase4/topo-pit` | The DTM as the model topography; a pit shell constrained by the permit, protection forest, river buffer and neighbouring permit; the shell on the map, in the GeoPackage and in PostGIS | 0027–0028 | TD-027–028 |
| B | `phase4/interop-site` | Constraint layers and the DTM exported in the mine grid; the mine grid published as a machine-readable CRS; the site's blind defect result | 0029–0030 | TD-029–030 |

## 3. Acceptance criteria

### Workstream A: topography and the constrained pit shell

| AC | Criterion |
|---|---|
| AC84 | **DTM as the model topography.** The geological model's ground surface comes from the project DTM (the synthetic DTM the pipeline already uses to check collars), sampled on a regular grid over the model extent, not from an interpolation of the collar elevations. The collar elevations stay as a check against the DTM, reported by the model step. The topography RMSE against the true ground is reported next to the earlier 24.1 m, with the change in model agreement and in the statement. Tests, written first: the modeller receives the DTM surface; blocks above the DTM are air; the block model reaches the highest DTM point. `docs/methodology.md` and `docs/limitations.md` are updated. |
| AC85 | **Pit shell constrained by GIS layers.** A constraint mask on the pit grid is built from the layers the repository already models: outside the permit; protection forest where open-pit mining is prohibited (`OPEN_PIT_PROHIBITED`); the river buffer (sempadan sungai, the spatial plan's river margin zone); the neighbouring permit. A constrained cell cannot be mined, so the shell cannot include it: in the maximum-closure problem it carries a cost larger than the value of every positive cell together, which keeps the precedence exact. The unconstrained and the constrained shells are reported side by side; the tonnes and contained metal lost are reported for each constraint alone and cumulatively in a stated order; the statement is reported inside the constrained shell. Test, written first, on a small hand-checkable grid: a forbidden cell drops out of the shell together with every cell whose slope precedence needs it. |
| AC86 | **On the map and in the database.** The outlines of both shells are drawn on the A3 permit sheet. A GeoPackage layer holds the 2D footprint of each shell (and a 3D pit-floor layer, because it is cheap), with its entries in the standards and the data dictionary. A PostGIS function reports each shell's overlap in hectares with each constraint layer, and the `postgis` CI job compares it with the Python result. |
| AC87 | **Documents.** A methodology section on the constrained RPEEE with a table of tonnes lost per constraint; the limitations say what is still not mine planning; TD-001 is updated (and TD-027/028 opened if needed); ADR-0027 records the constraint approach and ADR-0028 the DTM decision; the README carries the statement row and the line "constrained by permit, protection forest, river buffer and neighbouring IUP". Accepted ADRs are not edited. Every resource statement keeps its labels: synthetic data, illustrative, not JORC 2012 or KCMI 2017 compliant, no Competent Person. |

### Workstream B: interoperability in the mine grid and the site

Placeholders: workstream B states the criteria on its branch.

| AC | Criterion |
|---|---|
| AC88 | Constraint layers exported in the mine grid (to be detailed by workstream B). |
| AC89 | The DTM exported in the mine grid (to be detailed by workstream B). |
| AC90 | The mine grid published as a machine-readable CRS (to be detailed by workstream B). |
| AC91 | The site's blind defect result stated as measured (to be detailed by workstream B). |

### Integration and review

| AC | Criterion |
|---|---|
| AC92 | **Merge, regenerate, gates.** Both branches merge into `main`. The pipeline runs on every configuration, figures and documents are regenerated, and every gate passes: ruff, format, mypy, import-linter, the full test suite with the coverage gate, `pgm all` on ci-small and the default chain step by step, `pgm standards check` with 0 violations, and green CI including the live `postgis` job. No new runtime or development dependency. |
| AC93 | **Blind re-review.** A new reviewer with no access to earlier reviews or build instructions scores the repository with the same weighted rubric, and the score is reported to the owner. |

## 4. Out of scope

Same as spec 004: real or proprietary data, validation in licensed commercial software, mine
scheduling, and any claim of software proficiency. The constrained shell remains a test of
reasonable prospects, not mine planning: no pushbacks, no schedule, no discounting, no geotechnical
design of the walls against a constraint boundary.

## 5. Status

| AC | Status | Evidence or open point |
|---|---|---|
| AC84 | Done (workstream A) | DTM ground, 10 m grid (ADR-0028): topography RMSE 0.60 m against 24.1 m; collar RL minus DTM mean +0.05 m, RMS 0.78 m; lithology 97.27 / 98.33 % (logs / truth), was 97.35 / 98.41 %; stock F1 0.849; unconstrained statement 60 Mt (was 57 Mt). Tests: `test_topography.py`, `test_dtm_topography.py`, `test_geomodel_usecases.py` |
| AC85 | Done (workstream A) | ADR-0027: statement inside the constrained shell, 31 Mt at 0.22 % Cu, 0.23 g/t Au (67 kt Cu, 224 koz Au); the river buffer alone removes 29 Mt reported (79 kt Cu, 250 koz Au); the other three lose nothing on the default data. Tests: `test_pit.py` (hand-checkable section), `test_pit_constraint_report.py`, `test_pit_constraint_mask.py`, `test_pit_shell_report.py` |
| AC86 | Done (workstream A) | `bm_pit_shell_pl`, `bm_pit_floor_pl3d`, both outlines on `01_permit_a3`; `pit_shell_overlap` / `v_pit_shell_overlap` tested live in the `postgis` job (CI run 48703243673, 21 live tests passed); standards check 40 layers, 0 violations |
| AC87 | Done (workstream A) | Methodology Sections 5, 9 and 10; limitations; TD-001 updated, TD-027 and TD-028 opened; ADR-0027, ADR-0028; README statement row and constraint line; CHANGELOG |
| AC88 | Open (workstream B) | |
| AC89 | Open (workstream B) | |
| AC90 | Open (workstream B) | |
| AC91 | Open (workstream B) | |
| AC92 | Open | |
| AC93 | Open | |
