# QGIS Processing model against the pipeline: permit overlap in hectares

Model `gis/qgis/permit_overlap_ha.model3`, run with `qgis_process` (ellipsoid EPSG:7030) on `outputs/gis/porphyry_geomodel.gpkg` on 2026-12-11. Synthetic data.

| category | class | status | pipeline (ha) | QGIS (ha) | difference (ha) |
|---|---|---|---|---|---|
| forest_area | HL | OPEN_PIT_PROHIBITED | 25.147 | 25.147 | -0.0001 |
| forest_area | HP | APPROVED_SYNTHETIC | 27.366 | 27.366 | +0.0005 |
| forest_area | HPT | REQUIRED_NOT_HELD | 37.481 | 37.481 | +0.0003 |
| spatial_plan | MIN | - | 211.010 | 211.010 | -0.0003 |
| spatial_plan | PLANT | - | 109.291 | 109.291 | +0.0001 |
| spatial_plan | PROT | - | 22.245 | 22.245 | -0.0001 |
| neighbour_permit | IUP_EXP | - | 13.815 | 13.815 | -0.0004 |
| land_parcel | COMMUNITY | - | 10.175 | 10.175 | -0.0001 |
| land_parcel | PLANTATION_LEASE | - | 13.138 | 13.138 | +0.0002 |

Largest absolute difference: **0.0005 ha** (within the 0.01 ha tolerance).
Pipeline classes with no polygon in an overlay layer (the remainder of the permit, not a feature): forest_area/APL, spatial_plan/NONE.
