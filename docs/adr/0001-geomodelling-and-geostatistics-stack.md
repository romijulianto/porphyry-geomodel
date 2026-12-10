# ADR-0001: Geomodelling and geostatistics stack

Status: Accepted (2026-12-10)

## Context

The owner proposed open-source equivalents of commercial mining software: GemPy + PyVista for
Leapfrog Geo, PyGSLIB + GemPy for Surpac/Micromine estimation, MiningPy + Pyomo for Datamine
Studio OP, QGIS + CloudCompare for survey and mapping. The MVP must install with `uv` on Windows
and Ubuntu under Python 3.12 and run in CI.

## Decision

1. **Implicit 3D geological modelling: GemPy (v3 line) + PyVista.** Kept as proposed: GemPy is
   the reference open-source implicit modeller (co-kriging of interface potential fields) and
   PyVista renders and exports the model.
2. **Geostatistics: gstools for variography and covariance models, plus a project-owned local
   ordinary kriging engine** (scipy KD-tree search neighbourhood, batched linear solves),
   instead of PyGSLIB. PyGSLIB depends on compiled Fortran GSLIB builds and has not kept pace with
   current Python, which makes installs on Python 3.12 / Windows and CI fragile. gstools is
   maintained and pip-installable; owning the kriging step keeps the method transparent and
   testable (unit tests against hand-solved systems). GeostatsPy may be used for declustering and
   plots if it installs cleanly. Verify both at implementation; if a library fails, record it in a
   superseding ADR rather than vendoring binaries.
3. **Pit optimisation (MiningPy + Pyomo / pseudoflow): deferred** to phase 2 (TD-001). It is mine
   planning rather than the GIS and geology data work the target role assesses.
4. **Mapping: QGIS as the desktop and cartographic tool** (GeoPackage + QML styles; a `.qgz`
   built with QGIS 4 when available locally). CloudCompare is not needed: the MVP has no point
   cloud; topography is a synthetic DEM handled with numpy, rasterio-free.

## Consequences

The estimation engine is code the project maintains, so it carries its own tests and a
validation against the known true field. Swapping GemPy or the estimator later only touches one
adapter, because both sit behind ports (ADR-0002).
