# ADR-0029: Mine-grid deliverables, a published mine-grid definition, and site claims computed from the run

Status: Accepted (2026-12-11) · Spec 005 workstream B, AC88 to AC91 · Refines ADR-0012 (mine grid),
ADR-0015 and ADR-0025 (interop) and ADR-0019 (blind set)

## Context

A mine team that receives the model needs the surface constraints and the terrain in the same local
grid as the drillholes and blocks, and needs the grid defined in a form it can load, not only as a
fitted object inside this code. Until now the GIS layers stayed on SRGI2013 / UTM 50S, the terrain
was not exported, and the home page stated as a literal that all injected defects are detected,
although the blind set shows 70 % for defects of kinds the rules were not written for.

## Decisions

1. **A separate step, `pgm minegrid`, after `pgm target`.** The constraint layers are read from the
   project GeoPackage (EPSG:9490), because that is the published, standards-checked form and the
   drill targets exist only there. `pgm interop` runs before the GIS chain (the stock footprint it
   imports back feeds the block layers), so the layers cannot be exported inside it without
   reordering the pipeline. `pgm all` calls `minegrid` last. `pgm interop` only gains the
   definition files and the reference in the block CSV sidecar. Alternative rejected: rebuild the
   layers from the settings inside `pgm interop`; the targets would be missing and a second source
   of truth for the overlays would exist.
2. **Layers are closed 3D polylines draped on the DTM.** Each polygon's exterior ring goes through
   `MineGridTransform.from_utm`; Z is the DTM level at the transformed position. Holes are refused,
   not dropped. The river buffer is the spatial-plan zone with the configured code (`PROT`); the
   plan layer keeps the others. Formats: DXF (named layers, ezdxf audit and GDAL/OGR), OMF (`omf`
   package), GOCAD PLine and Surpac-style strings. The last two are **unverified** layouts (no
   vendor specification read; ADR-0015 applies), covered by this repository's own reader only.
   Tolerance 1e-6 m, read back through the inverse transformation against the UTM source.
3. **The DTM is exported decimated, and the decimation is stated.** A 10 m grid (ASCII grid, values
   at cell centres, RL to the millimetre, no `.prj` because the mine grid has no EPSG or ESRI form)
   and a TIN of every fourth node with the better of the two diagonals per cell (TSurf, DXF 3DFACE,
   OMF). The statement (nodes kept, triangles, largest and RMS difference at the source nodes) goes
   into the sidecar and the report, and a test reproduces it from the files with an independent
   interpolator. Alternative rejected: adaptive decimation (quadric edge collapse): more code and no
   gain that matters for a synthetic terrain; a coarser uniform TIN with a stated error is easier
   to audit.
4. **The mine grid is published as three files in `gis/mine_grid/`** (committed, deterministic):
   `mine_grid.json` (parameters, standard errors, control points, residuals, pipeline, WKT2),
   `mine_grid.wkt` (WKT2 engineering CRS) and `mine_grid.proj` (a PROJ pipeline of two affine steps
   from EPSG:9490 to X, Y, RL). A WKT2 BoundCRS carrying the affine transformation was tried: PROJ
   9.8.1 parsed it, pyproj could not build a transformer from it, so the pipeline is the
   transformation and the WKT2 names the system. The pipeline is the same transformation as
   `MineGridTransform` written for PROJ (difference 0 m at the control points, 4e-12 m over 3 km;
   tests bound it at 1 mm), not an independent determination of the grid. Standard errors of scale
   and rotation come from the fit as before; `tx` and `ty` are reported with the warning that they
   sit at the mine-grid origin and are correlated with the rest, next to the standard error of the
   reference point (4.4 mm), which is the useful number. Every JSON sidecar of the interop step
   carries `mine_grid_definition` (name, relative path, SHA-256).
5. **Vendor menu names only where an official page was read.** `docs/interoperability.md` gives
   Micromine, Datamine Studio EM and Leapfrog Geo with URL and date (2026-12-11) and says Surpac is
   unverified (only community posts were reachable). The Leapfrog page says the project coordinate
   system is informational and does not convert data, which is why the pipeline has to be applied
   before import.
6. **Site claims come from the run.** `collect_facts` matches each injected defect of the manifest
   to what this run reported: a validator type is found by an issue **of the same type** on the
   hole or sample the manifest names; a QA/QC type by the QA/QC summary (flagged batch, contaminated
   blank, CRM mislabel). The page prints "all N injected defects of K types found by rules written
   for those types" only when every one is found, otherwise "D of N ...". The blind-set line is
   read from `outputs/blind/blind_recall.json`, which now records the configuration it was run
   with; a result for another configuration is not shown ("not run for this build"), so both
   numbers come from one run. The Pages workflow runs `pgm blind` before `pgm site`. A template test
   fails on a hard-coded defect count, "all ... detected" or a literal recall. Other literals moved
   to the run: the mean-gate limit ("within 5 %" removed: the limit is in the validation appendix),
   the Cu shell level (from `scene.json`) and the contour levels of the map (from the data).

## Consequences

- The default run: all 53 injected defects of 13 types found by rules written for those types; blind
  set 61 of 87 found (70 %), 0 false positives. The first number is a check that each rule finds the
  case it was written for; the second is the one that says something about unseen defects.
- `pgm blind` needs the default 120 holes (the ci-small configuration has too few holes), so a
  ci-small site shows "blind set: not run for this build".
- A new injected defect type needs an entry in `QAQC_CHANNELS` if the QA/QC review, not the
  validator, finds it; otherwise it counts as not found, which is the safe direction.
- TD-029 and TD-030 record what is left open.
