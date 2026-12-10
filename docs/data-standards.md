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
| `pl` | Polygon | `permit_boundary_pl`, `target_drill_pl` |
| `tbl` | no geometry | attribute tables: `dh_assay_tbl` (never `tbl3d`) |

| Theme | Content | Allowed EPSG |
|---|---|---|
| `dh` | drillholes: collars, traces, composites, downhole tables | 32750 |
| `geol` | geology and model products | 32750 |
| `geochem` | surface geochemistry | 32750 |
| `geophys` | geophysical surveys | 32750 |
| `bm` | block model products | 32750 |
| `target` | targets and prospectivity | 32750 |
| `permit` | permit boundary and vertices | 32750 |
| `ref` | regional and reference data | 4326 |
| `field` | field data collection | 32750 or 4326 |

Examples: `dh_collar_pt`, `dh_trace_ln3d`, `geochem_soil_pt`, `geophys_mag_pt`,
`target_drill_pl`, `permit_boundary_pl`, `ref_porphyry_deposit_pt`, `field_outcrop_pt`.
The system table `meta_layer` is exempt.

## 2. Files

| What | Pattern | Example |
|---|---|---|
| Project GeoPackage | `porphyry_geomodel.gpkg` (EPSG:32750 layers; the regional `ref_` layer is EPSG:4326) | `outputs/gis/porphyry_geomodel.gpkg` |
| Rasters | `<theme>_<subject>_<what>[_<cell>].tif`, one band, CRS declared | `geophys_mag_tmi.tif`, `target_prospectivity.tif` |
| Web exports | `<layer>_wgs84.geojson` (EPSG:4326, RFC 7946) | `dh_collar_pt_wgs84.geojson` |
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

## 4. Required fields and code lists

`layer_keys.csv` lists the key fields per layer (tied to the PostGIS DDL by a test);
`layer_fields.csv` lists the required attributes per layer; a field bound to a code list may
only hold codes of that list. Attribute names are lowercase snake case, with units as a suffix
(`_m`, `_pct`, `_ppm`, `_ppb`, `_nt`, `_deg`, `_ha`, `_t_m3`).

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
| hole type | `hole_type.csv` | DD, RC, RCD (RC pre-collar with a diamond tail) |
| confidence | `confidence.csv` | HIGH, MED, LOW |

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
| `STD-META` | `meta_layer` row exists, is complete, ISO date, synthetic flag set, CRS consistent |
| `STD-PK` | the key fields of `layer_keys.csv` exist and hold no duplicate key (the PostGIS primary keys; SQLite stores duplicates silently) |

Each rule has a unit test with a fake inspector and an integration test against a deliberately
broken copy of the produced GeoPackage (`tests/integration/gis/test_standards_check.py`). To add a
rule, write a class with a `rule` attribute and a `check(ctx)` method and add it to `DEFAULT_RULES`.
