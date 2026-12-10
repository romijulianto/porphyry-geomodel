# Field data collection (UC-7)

All data in this repository is synthetic and the prospect is fictional; the workflow below is the
real one, so the same files can be used for a live programme.

## What is provided

| Artefact | Produced by | Purpose |
|---|---|---|
| `outputs/field/field_mapping_template.gpkg` | `pgm field template` | Empty template for QGIS and QField: layers `field_outcrop_pt`, `field_rockchip_pt`, `field_soil_pt` in EPSG:4326 |
| `outputs/field/field_survey_sample.gpkg` | `pgm field template` | A sample dataset "as returned from the field": 54 records, 12 of them invalid on purpose |
| `outputs/field/field_import_report.md`, `field_rejected.csv` | `pgm field import` | What was loaded and what was rejected, with reasons |
| `field_*_pt` layers in `outputs/gis/porphyry_geomodel.gpkg` | `pgm field import` | Valid records reprojected to EPSG:32750 |

The code is `domain/field_data.py` (layer specification and validation rules),
`application/import_field_data.py` (the import use case) and `infrastructure/field_gpkg.py`
(GeoPackage template, reader and store).

## The template

Fields (`R` = required). The lists come from `src/porphyry_geomodel/standards/*.csv`, the same
files `pgm standards check` uses; a test keeps the required fields in step with `layer_fields.csv`.

| Layer | Fields |
|---|---|
| `field_outcrop_pt` | `obs_id` R, `observed_on` R, `geologist`, `lith_code` R (lithology), `alteration` R (alteration), `weathering` R (weathering), `strike_deg` 0-360, `dip_deg` 0-90, `notes` |
| `field_rockchip_pt` | `sample_id` R, `sample_type` R (only `ROCK_CHIP`), `observed_on` R, `geologist`, `lith_code` R, `alteration` R, `mineralisation`, `notes` |
| `field_soil_pt` | `sample_id` R, `sample_type` R (only `SOIL`), `observed_on` R, `geologist`, `depth_cm` R 0-200, `horizon`, `notes` |

Constraints are written in three places so that a violation is caught as early as possible:

1. **GeoPackage schema extension** (`gpkg_data_columns`, `gpkg_data_column_constraints`): enum
   constraints for every code-listed column and a range constraint for `depth_cm`, `strike_deg` and
   `dip_deg`. GDAL reads these as field domains, so QGIS offers them as drop-down lists (verify in
   your QGIS version: field-domain support arrived in QGIS 3.26, and the form widget can always be set
   by hand under *Layer Properties > Attributes Form > Value Map*).
2. **SQLite triggers** (26 of them, `trg_<layer>_<column>_<enum|date|range>_<ins|upd>`): the
   database itself rejects an out-of-list code, an out-of-range number or a date that is not
   `YYYY-MM-DD`, whichever application writes the row. Tests append invalid rows through GDAL and
   expect the write to fail.
3. **Import checks** (below): required attributes, real calendar dates, no future dates, a GPS fix,
   distance from the project and duplicate identifiers cannot be expressed as column constraints, so
   they are checked when the data comes back.

## Packaging for QField (QFieldSync)

1. In QGIS, open a new project in EPSG:32750 (or 4326), add the three layers from
   `field_mapping_template.gpkg` and add the project GeoPackage layers that help in the field
   (`geochem_soil_pt`, `target_drill_pl`, `permit_boundary_pl`; styles in `gis/styles/*.qml`) plus a
   basemap.
2. Check the forms: *Layer Properties > Attributes Form*. Drop-downs should already show the value
   lists; mark the required fields as **Not null** and set `observed_on` to a Date widget with the
   default expression `format_date(now(), 'yyyy-MM-dd')`.
3. Install the **QFieldSync** plugin (*Plugins > Manage and Install Plugins*). Open *Project >
   Properties > QField* and set the action for the template layers to **Directly access the
   dataset** (a GeoPackage supports it); layers that are only for reference can use **Copy**.
4. Run *Plugins > QFieldSync > Package for QField*, choose an empty folder and press *Create*. The
   result is a folder with the project and a copy of the GeoPackage.
5. Copy the folder to the device (or publish through QFieldCloud) and open it in QField. Collect
   points with the GPS; QField writes straight into the template layers.
6. Copy the folder back and run:

   ```text
   uv run pgm field import path/to/field_mapping_template.gpkg --config configs/default.yaml
   ```

   Add `--real` for real survey data: the default marks loaded records as synthetic, as in the sample.

What has been verified: the template and the import are tested in this repository (GDAL level:
domains, triggers, EPSG, standards check). The QGIS form widgets and the QFieldSync packaging on a
device have **not** been exercised here; follow the checks in steps 2 and 4 on first use.

## Import rules

`pgm field import <file>` reads every `field_*_pt` layer of the file, converts positions to WGS 84
and reports each failing record with all reasons. A record is rejected when:

- a required attribute is empty;
- a code is not in its list (lithology, alteration, weathering, sample type; the layer also fixes
  the sample type);
- `observed_on` is not a real `YYYY-MM-DD` date or lies in the future;
- a number is out of range (`depth_cm`, `strike_deg`, `dip_deg`) or whole numbers are fractions;
- there is no position, the position is outside the WGS 84 range or is exactly 0, 0 (no GPS fix);
- the position is further than `gis.field.max_distance_m` (default 5 km) from the project centre;
- the identifier already exists in the project layer or repeats in the file (importing the same
  file twice therefore loads nothing new).

Valid records are appended to the project layers in EPSG:32750. The layer metadata keeps the first
source; a layer that mixes synthetic and real records is flagged as not synthetic.

## Sample dataset

`pgm field template` writes 54 records around the prospect: 42 valid (12 outcrops with
lithology and alteration consistent with the deposit zoning, 10 rock chips, a 5 x 4 soil grid) and
12 invalid:

| Layer | Invalid record | Rule |
|---|---|---|
| outcrop | `lith_code` = `XYZ` | not in code list |
| outcrop | `observed_on` = `14/03/2026` | not an ISO date |
| outcrop | `obs_id` = `OC-001` again | repeated id |
| outcrop | `dip_deg` = 140 | above 90 |
| rock chip | empty `sample_id` | required |
| rock chip | `sample_type` = `SOIL` | wrong type for the layer |
| rock chip | `alteration` = `QSP` | not in code list |
| soil | `depth_cm` = -5 and 400 | out of range |
| soil | `observed_on` = 2099-01-01 | in the future |
| soil | position 0, 0 | no GPS fix |
| soil | position 250 km away | outside the project |
