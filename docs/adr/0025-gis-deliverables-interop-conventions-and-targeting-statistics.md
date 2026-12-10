# ADR-0025: GIS deliverables, vendor-verified interop conventions and targeting statistics

Status: Accepted (2026-12-11) · Refines ADR-0013 (targeting validation) and ADR-0015 (interop) ·
Spec 004 AC77 to AC81

## Context

The second review asked for deliverables a mining GIS team opens without the pipeline (a QGIS
project), for exports that follow what vendors document instead of what the author assumed, for
3D figures that carry a scale and an orientation, and for a targeting number that states how
certain it is. Five decisions follow.

## Decisions

1. **QGIS is an external, optional tool, driven by scripts outside the runtime (AC77, AC78).**
   `gis/qgis/build_project.py` runs with the QGIS 4.2.3 bundled Python (headless,
   `QT_QPA_PLATFORM=offscreen`) and writes `porphyry_geomodel.qgz`, an A3 permit layout and an A3
   target atlas. `build_model.py` writes `permit_overlap_ha.model3`; `compare_overlap.py` runs it
   with `qgis_process` and compares it with the pipeline's `permit_overlap_tbl`. The repository
   gets no dependency: the scripts import `qgis`, which only the QGIS Python provides, and a
   pytest that reads the `.qgz` as zip plus XML with the standard library guards the committed
   file (relative sources, layer names, layout items, atlas coverage, no absolute path and no
   login name inside). Alternative rejected: a `pyqgis` dependency in the runtime, which is
   neither pip-installable nor needed to read the result. The committed project and renders are
   refreshed by running the script after a pipeline run.
   *Version.* A project saved by QGIS 4 should be opened in QGIS 4 (3.x may refuse or drop
   items); QGIS 4.2.3 is the only version it was built and checked with.
2. **Overlap in hectares is the pipeline's definition, checked, not replaced (AC78).** The
   pipeline intersects on UTM and takes geodesic areas on WGS84; the model intersects with
   `native:intersection` and calculates areas on the same ellipsoid. The two agree to 0.0005 ha
   on the default data (`gis/qgis/overlap_comparison.md`). The ArcGIS Pro equivalents are listed
   from Esri's documentation; the author does not claim to have used ArcGIS Pro.
3. **A profile follows a vendor convention only when an official page states it (AC79).**
   Datamine (`DIPMETH`, default 1, positive down) and Micromine (negative down) are confirmed
   and tested; the Datamine profile therefore writes the dip with the sign flipped and its
   reader restores the source sign. Leapfrog was confirmed earlier. Surpac is **unverified**: no
   official page stating the dip sign could be reached, so the profile keeps its behaviour, the
   documentation says so, and it tells the user how to check on import. Header names are this
   project's choices unless a vendor page names a field. The export count is derived from code:
   `DISTINCT_FORMATS` (6) and `DRILLHOLE_CSV_PROFILES` (4), "6 export formats plus 4 package
   header profiles of the drillhole CSV", not a count of files.
4. **3D figures are annotated in the scene, and the grade ramp is stated (AC80).** A scale bar,
   a north arrow and axes labelled "X (mine grid)", "Y (mine grid)" and "RL" are added by a
   cartography module so every 3D view has them; RL ticks are true elevations even under vertical
   exaggeration. Drillholes in the grade views are coloured by Cu in doubling classes on a log
   scale, so the range from the detection limit to the highest grade stays visible; the other
   views are captioned with what they show. The estimation figures are out of this decision
   (workstream F).
5. **Targeting reports uncertainty and does not pool media (AC81).** Soil is a regular
   systematic sample and is the only geochemistry gridded. Rock chips are biased outcrop samples
   with another support; they are posted as points on the map and in the evidence description,
   and are not model input. The AUC carries a seeded percentile bootstrap interval, both by cell
   and by 100 m spatial block (the block interval is the one to quote, because neighbouring cells
   are strongly correlated), and the report states the positive-cell count and, below 30
   positives, what that means for the AUC and for the fold spread. Default data: AUC 0.977,
   block interval 0.960 to 0.994, 18 positive cells.

## Consequences

- The `.qgz` is a binary artefact that changes on every rebuild; it is rebuilt only when the
  GeoPackage layers or styling change.
- Two `Unverified` items remain in interop (Surpac dip sign and field names); they stay in
  TD-008 until a licensed package or an official page settles them.
- The AUC is reported with a wider honest interval than before. Nothing was tuned to move it.
- TD-025 and TD-026 record what is left open.
