# Spec 005, workstream B: constraint layers and the DTM in the mine grid, a machine-readable mine grid, honest site claims

Status: Implemented (2026-12-11) · Branch `phase4/interop-site` · Extends specs 001 to 004 · Integration
merges this file into `specs/005-third-review-remediation.md` (workstream A owns that file and
AC84 to AC87; this one owns **AC88 to AC91**) · Owner: Romi Julianto

## 1. Why

A mine geologist who receives the model in Leapfrog, Datamine, Surpac or Micromine needs the
surface constraints (permit, forest, spatial plan, river margin, neighbouring permit, drill
targets) and the terrain in the same local grid as the drillholes and block model, and needs to
know how that grid is defined without running this repository. Until now `pgm interop` wrote the
drillholes, model surfaces and blocks in the mine grid, but the GIS layers stayed in SRGI2013 /
UTM 50S, the terrain was not exported, and the mine grid existed only as a fitted object inside the
code. Separately, the landing page said that all injected defects are "detected" as a literal,
although the blind set shows that rules written for the injected types find 70 % of defects they
were not written for.

Everything stays synthetic and fictional. No file is claimed to import in a commercial package.

## 2. Acceptance criteria

| AC | Criterion |
|---|---|
| AC88 | **Constraint layers in the mine grid.** The permit boundary, the protection-forest overlay, the spatial-plan overlay, the river-margin buffer, the neighbouring IUP and the drill targets are exported in the mine grid as DXF (one named layer each, 3D polylines with Z from the DTM), GOCAD PLine, Surpac-style strings (labelled unverified) and OMF line sets. Each layer is transformed from SRGI2013 / UTM 50S through the fitted Helmert mine grid. Each format is read back by an open reader where one exists (ezdxf audit and GDAL/OGR through pyogrio for the DXF, the `omf` package for OMF) and by the repository's own reader otherwise; the coordinates, taken back through the inverse transform, equal the source within 1e-6 m. |
| AC89 | **DTM in the mine grid.** The DTM is exported as a decimated TIN (GOCAD TSurf, DXF 3DFACE, OMF surface) and as an ESRI ASCII grid with a JSON sidecar that states the mine-grid definition. The decimation (source spacing, TIN spacing, triangle count, largest and RMS vertical difference to the source DTM) is stated in the sidecar and the report. Tests read the files back and sample elevations against the source DTM. |
| AC90 | **Machine-readable mine grid.** `gis/mine_grid/` holds a WKT2 engineering CRS, a PROJ pipeline string (UTM 50S to mine grid, with the inverse), and a JSON definition with the four Helmert parameters, their standard errors, the control points and the residuals. Every JSON sidecar of the interop step (block CSV and the new sidecars) references that definition. A pyproj test shows that the pipeline reproduces the repository's Helmert transformation within 1 mm at the control points and at the collars. `docs/interoperability.md` explains how to set up the local grid in a package; vendor menu names appear only where an official page was read (URL and date), otherwise the text is generic. |
| AC91 | **Site honesty about defects.** No site template states that all injected defects are detected, and none holds a literal defect count. The landing page computes, from the outputs of the run that builds it, the injected-defect detection ("all N injected defects of K types found by rules written for those types", or the actual figure if some are missed) and the blind-set result ("blind set: D of N found (P %), F false positives"). A test fails if a template hard-codes a defect count or "all detected". The other templates were checked for literal claims that belong to the run, and those found were moved to the run's outputs. |

## 3. Out of scope

- The pit shell, the DTM as model topography and the river-buffer geometry (workstream A).
- Opening any file in Leapfrog, Datamine, Surpac or Micromine (no licence; TD-008).
- Real coordinates, a real DEM or a real permit.

## 4. Status

Implemented on `phase4/interop-site` (2026-12-11); integration records the final status in
`specs/005-third-review-remediation.md`. Default-run values: 53 of 53 injected defects of 13 types
found; blind set 61 of 87 (70 %), 0 false positives. Decisions: ADR-0029; open items: TD-029,
TD-030.
