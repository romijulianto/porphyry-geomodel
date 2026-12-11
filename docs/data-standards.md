# Data standards (UC-2)

All data in this repository are **synthetic and the location is fictional**. The standard below
is enforced by code: `uv run pgm standards check [file.gpkg]` validates a GeoPackage and exits
with code 1 on any violation. The rules, themes and code lists live in
`src/porphyry_geomodel/standards/*.csv` and `src/porphyry_geomodel/domain/standards.py`.

## 1. Layer names

`<theme>_<subject>_<geom>` in lowercase snake case (`[a-z0-9_]`, no spaces, no capitals).

| Suffix | Geometry | Notes |
|---|---|---|
| `pt` | Point | `3d` is appended when the geometry carries Z: `dh_composite_pt3d` |
| `ln` | LineString | `dh_trace_ln3d` |
| `pl` | Polygon | `permit_boundary_pl`, `target_drill_pl`, `land_forest_pl`, `bm_pit_shell_pl` (MultiPolygon is accepted); `3d` is appended when the polygon carries Z: `geol_stock_tin_pl3d`, `bm_pit_floor_pl3d` |
| `tbl` | no geometry | attribute tables: `dh_sample_tbl`, `dh_result_tbl` (never `tbl3d`) |

| Theme | Content | Allowed EPSG |
|---|---|---|
| `dh` | drillholes: collars, traces, composites, downhole tables | 9490 |
| `geol` | geology and model products | 9490 |
| `geochem` | surface geochemistry | 9490 |
| `geophys` | geophysical surveys | 9490 |
| `bm` | block model products | 9490 |
| `target` | targets and prospectivity | 9490 |
| `permit` | permit boundary and vertices | 9490 |
| `ref` | regional and reference data | 4326 |
| `field` | field data collection | 9490 or 4326 |
| `land` | synthetic land-status overlays: forest area, spatial plan, neighbouring permit, parcels | 9490 |

Examples: `dh_collar_pt3d`, `dh_trace_ln3d`, `geochem_soil_pt`, `geophys_mag_pt`,
`target_drill_pl`, `permit_boundary_pl`, `land_parcel_pl`, `ref_porphyry_deposit_pt`, `field_outcrop_pt`.
The system table `meta_layer` is exempt.

## 2. Files

| What | Pattern | Example |
|---|---|---|
| Project GeoPackage | `porphyry_geomodel.gpkg` (EPSG:9490, SRGI2013 / UTM zone 50S; the regional `ref_` layer is EPSG:4326) | `outputs/gis/porphyry_geomodel.gpkg` |
| Rasters | `<theme>_<subject>_<what>[_<cell>].tif`, one band, CRS declared | `geophys_mag_tmi.tif`, `geophys_mag_as.tif`, `target_prospectivity.tif` |
| Web exports | `<layer>_wgs84.geojson` (EPSG:4326, RFC 7946) | `dh_collar_pt3d_wgs84.geojson` |
| Maps | `<number>_<subject>_a3.pdf/.png` | `01_permit_a3.pdf` |
| Field template | `field_mapping_template.gpkg` | `outputs/field/` |

## 3. Required metadata

Each layer has a row in the table `meta_layer` (and `gpkg_contents.identifier/description` is
filled from it):

| Field | Rule |
|---|---|
| `title` | non-empty |
| `source` | non-empty (for this project: the synthetic generator, or the public source) |
| `crs_epsg` | equals the layer CRS; spatial layers must declare an EPSG code the theme allows |
| `created` | ISO date `YYYY-MM-DD` |
| `synthetic` | `1` for synthetic data, `0` for public data (e.g. the USGS regional deposits) |
| `license` | non-empty (synthetic data: CC BY 4.0; public data keep their own license) |
| `vertical_datum` | required for layers with a Z coordinate: the height reference (EGM2008 height, EPSG:3855, orthometric, and how RL relates to it) |

## 4. Required fields and code lists

`layer_keys.csv` lists the key fields per layer (tied to the PostGIS DDL by a test);
`layer_fields.csv` lists the required attributes per layer; a field bound to a code list may
only hold codes of that list. Attribute names are lowercase snake case, with units as a suffix
(`_m`, `_pct`, `_ppm`, `_ppb`, `_nt`, `_deg`, `_ha`, `_t_m3`).

The assay store (spec 005, ADR-0033) is three tables of the same theme: `dh_sample_tbl` (key `sample_id`), `dh_dispatch_tbl` (key `sample_id` and `batch_id`) and `dh_result_tbl` (key `result_id`; `result_type` bound to the code list `result_type`). `dh_assay_tbl` stays as the flat best-value export for GIS clients, keyed by `sample_id`; PostGIS holds the three store tables and the view `v_assay` instead.

The drillhole database tables added by spec 003 (`dh_alteration_tbl`, `dh_recovery_tbl`,
`dh_density_tbl`, `dh_seqcu_tbl`, `dh_multielement_tbl`) follow the same `dh_` theme and `_tbl`
suffix; their keys are in `layer_keys.csv` and their required attributes in `layer_fields.csv`, and
the PostGIS DDL is held to the same keys by the constraint-parity test.

| List | File | Codes |
|---|---|---|
| lithology | `lithology.csv` | AND, VCL, POR, PO2, BRX, DYK |
| weathering | `weathering.csv` | LCH, OXD, SUP, HYP |
| alteration | `alteration.csv` | POT, PHY, PRO, ARG, SIL, UNA |
| sample type | `sample_type.csv` | SOIL, ROCK_CHIP, CORE, CHANNEL |
| QC type | `qc_type.csv` | crm, blank, duplicate (as written in the QC table) |
| result type | `result_type.csv` | original, reassay, umpire, duplicate (why an analysis was made; ADR-0033) |
| hole type | `hole_type.csv` | DD, RC, RCD (RC pre-collar with a diamond tail) |
| confidence | `confidence.csv` | HIGH, MED, LOW |
| forest function | `forest_function.csv` | HK, HL, HPT, HP, HPK, APL |
| forest-area use approval (PPKH) status | `ppkh_status.csv` | NOT_REQUIRED, REQUIRED_NOT_HELD, APPROVED_SYNTHETIC, OPEN_PIT_PROHIBITED (protection forest, UU 41/1999 Pasal 38(4); ADR-0020) |
| collar survey method | `survey_method.csv` | RTK_GNSS, DGPS, STATIC_GNSS, TOTAL_STATION, HANDHELD_GPS |
| downhole survey instrument | `survey_instrument.csv` | MAG_SS, MAG_MS, GYRO_NS, PLAN |
| north reference of a reading | `north_ref.csv` | MAG, TRUE, GRID, MINE |
| spatial-plan zone | `plan_zone.csv` | MIN, PLANT, PROT, SETTLE |
| parcel holder | `parcel_holder.csv` | COMMUNITY, PLANTATION_LEASE |

## 5. Rules checked by `pgm standards check`

| Rule | Checks |
|---|---|
| `STD-NAME` | name matches the pattern |
| `STD-THEME` | theme is in the table above |
| `STD-GEOM` | suffix agrees with the stored geometry type and Z |
| `STD-FIELDNAME` | attribute names are lowercase snake case |
| `STD-FIELD` | required fields exist |
| `STD-CODE` | values of code-list fields are in the list |
| `STD-CRS-DECLARED` | every spatial layer declares an EPSG code |
| `STD-CRS-ALLOWED` | the EPSG code is allowed for the theme |
| `STD-VDATUM` | a layer with a Z coordinate names its vertical datum in `meta_layer.vertical_datum` |
| `STD-META` | `meta_layer` row exists, is complete, ISO date, synthetic flag set, CRS consistent |
| `STD-PK` | the key fields of `layer_keys.csv` exist and hold no duplicate key (the PostGIS primary keys; SQLite stores duplicates silently) |

Each rule has a unit test with a fake inspector and an integration test against a deliberately
broken copy of the produced GeoPackage (`tests/integration/gis/test_standards_check.py`). To add a
rule, write a class with a `rule` attribute and a `check(ctx)` method and add it to `DEFAULT_RULES`.

## 6. Coordinate reference system

The horizontal datum of every deliverable is **SRGI2013 / UTM zone 50S (EPSG:9490)**; WGS 84
(EPSG:4326) is kept only for the regional reference layer and the web GeoJSON. Heights are
orthometric above EGM2008 (EPSG:3855), stated per 3D layer in `meta_layer.vertical_datum`
(`STD-VDATUM`). The reasoning, the numbers at the site and the legacy datums are in
`docs/geodesy.md` (ADR-0011).

The layers of theme `land` are synthetic overlays (forest-area status with a forest-area use
approval (PPKH) case and a protection forest where open-pit mining is prohibited, spatial plan, neighbouring permit, TM-3 parcels) and their titles say so; they are not
statements about any real area. `permit_overlap_tbl` holds the overlap of the permit with them in
hectares (ADR-0013).
