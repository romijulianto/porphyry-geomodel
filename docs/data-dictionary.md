# Data dictionary

All data are **synthetic and the location is fictional**. Units: metres (m), Cu in per cent (%),
Au in grams per tonne (g/t = ppm) in drillhole data and in parts per billion (ppb) in surface
geochemistry, other elements in ppm, magnetics in nanotesla (nT), angles in degrees. Coordinates
are in the local **mine grid** (RL = elevation + 1000 m) unless a field says UTM; GeoPackage
layers are in EPSG:9490 (SRGI2013 / UTM 50S) with Z = orthometric elevation above EGM2008 (EPSG:3855),
except `ref_` layers (EPSG:4326); see `geodesy.md`.
Layer naming and metadata rules are in `data-standards.md`.

## 1. Source tables (`data/raw/*.csv`, written by `pgm synth`)

| Table | Field | Type | Unit | Description |
|---|---|---|---|---|
| `collar` | `hole_id` | text | | Hole identifier (`BH001`...) |
| | `survey_method` | code | | How the collar was picked up, code list `survey_method` (the generator writes `RTK_GNSS` and `DGPS`) |
| | `easting`, `northing` | number | m | **Primary position**: SRGI2013 / UTM zone 50S (EPSG:9490), as the surveyor delivers it |
| | `ellipsoidal_height_m` | number | m | GNSS height above the ellipsoid (h), not an elevation |
| | `epoch` | number | decimal year | Observation epoch of the pickup |
| | `accuracy_m`, `accuracy_v_m` | number | m | Stated horizontal and vertical accuracy of the method (RTK 0.02/0.03, DGPS 0.5/1.0); metadata, no error is simulated (TD-020) |
| | `max_depth` | number | m | Hole length |
| | `hole_type` | code | | `DD` diamond core, `RCD` RC pre-collar with a diamond tail |
| | `drilled_on` | date | | Start date |
| | `precollar_m` | number | m | RC pre-collar depth (0 for a fully cored hole); no core, recovery or density exists above it |
| | `plan_azimuth`, `plan_dip` | number | deg | Planned orientation; used only when a hole has no survey (curation then flags it `survey_confidence = LOW`) |
| `survey` | `hole_id`, `depth` | text, number | m | Downhole station |
| | `azimuth` | number | deg | Reading clockwise from the instrument's north, `north_ref` |
| | `dip` | number | deg | Negative downward (-90 vertical down) |
| | `instrument` | code | | `MAG_SS` magnetic single-shot, `MAG_MS` magnetic multishot, `GYRO_NS` north-seeking gyro (code list `survey_instrument`) |
| | `north_ref` | code | | North of the reading: `MAG` magnetic, `TRUE`, `GRID` (UTM), `MINE` (code list `north_ref`) |
| | `survey_date` | date | | Date of the reading (sets the WMM field and declination of a magnetic reading) |
| | `declination_applied` | number | deg | WMM declination of the survey date, east positive, for `MAG` readings; empty otherwise |
| | `mag_field_nt`, `mag_dip_deg` | number | nT, deg | Total field and field dip the magnetic tool saw (the disturbance QC compares them with WMM); empty for a gyro |

On load, `CsvDrillholeRepository` derives the mine-grid collar (`x_mine`, `y_mine` through the
fitted Helmert transformation; `z_rl = (h - N) + 1000` with N from EGM2008) and converts every
azimuth to the mine grid through the azimuth chain (`docs/geodesy.md`, section 6; ADR-0021). The
processed and curated tables carry those mine-grid values next to the delivered ones.
| `sample` | `sample_id` | text | | Unique sample number; one row per physical sample interval (spec 005, AC97; ADR-0031) |
| | `hole_id`, `from_m`, `to_m` | | m | Interval (2 m) |
| | `sample_status` | code | | `ASSAYED`, or `NS` for an interval not sampled because of core loss (`sample_id` `NS-<hole>-<from>`; no result) |
| `dispatch` | `sample_id`, `batch_id` | text | | A sample sent to a laboratory batch; the key is the pair, because a sample is sent again for a re-assay or an umpire check |
| | `laboratory` | text | | `LFN` (the routine laboratory), `UMP` (the umpire laboratory) |
| | `lab_method` | text | | Preparation and analytical method (e.g. fire assay AAS for Au, four-acid ICP for Cu) |
| | `dispatched_on` | date | | Date the sample left the site (original batches: the sampling date; re-assay and umpire: after the original was reported) |
| `result` | `result_id` | text | | One row per analysis of one element; the key |
| | `sample_id`, `batch_id` | text | | The dispatch the analysis belongs to (a result of a batch the sample was never sent to is a defect) |
| | `element` | code | | `cu` or `au` |
| | `value` | text | %, g/t | The value **as delivered**: may hold the injected defects (strings such as `<0.005`, sentinels such as `-99`); empty for no result |
| | `unit` | code | | `pct` for Cu, `ppm` for Au |
| | `detection_limit` | number | %, g/t | Lower detection limit of the method (0.001 % Cu, 0.005 g/t Au; the generator writes the same for every result, a real laboratory reports its own) |
| | `method` | text | | Analytical method of the result |
| | `certificate_no` | text | | Laboratory certificate (one per batch; `LFN-<year>-<n>`, `LFN-<year>-R<n>` for re-assay batches, `UMP-<year>-<n>` for the umpire laboratory) |
| | `result_type` | code | | `original`, `reassay`, `umpire` or `duplicate` (code list `result_type`, section 6) |
| | `received_on`, `reported_on` | date | | Date the batch reached the laboratory and date it was reported |

The routine delivery has one `original` result per sample and element. `reassay` results exist for
every sample on the QA/QC re-assay request list and for no other; `umpire` results for about 5 % of
the pulps (stratified by Cu grade); `duplicate` results are the laboratory's own repeats of 2 % of
the samples. Which result an estimate uses is the **priority rule** of `domain/assay_store.py`
(ADR-0031), applied in curation and, as the view `v_best_value`, in PostGIS:

1. an accepted re-assay (a usable value) beats the original; of several, the latest reported one;
2. otherwise the original, when its value is usable (flag `ok` or `below_detection`);
3. otherwise there is no value and the sample keeps the flag of its original;
4. an umpire or duplicate result is a check and is never chosen; no rule lets an umpire result
   replace an original.

| `lithology` | `hole_id`, `from_m`, `to_m` | | m | Logged interval |
| | `lith_code` | code | | `AND` `VCL` `POR` `DYK` and, from spec 003, `PO2` (late low-grade phase) and `BRX` (breccia) |
| | `weathering` | code | | `LCH` `OXD` `SUP` `HYP` |
| `alteration` | `hole_id`, `from_m`, `to_m` | | m | Logged interval |
| | `alt_code` | code | | `POT` `PHY` `ARG` `PRO` `UNA` (potassic core, phyllic shell, argillic fringe and cap, propylitic halo); logged with errors near contacts |
| `recovery` | `hole_id`, `from_m`, `to_m` | | m | Core run (3 m) |
| | `recovery_pct`, `rqd_pct` | number | % | Recovery and RQD as a share of the run length; RQD never exceeds recovery |
| `density` | `hole_id`, `from_m`, `to_m` | | m | Core piece measured |
| | `density_t_m3` | number | t/m3 | Bulk density by the Archimedes method, treated as dry bulk density (the generator models no moisture). The resource report uses the mean per estimation domain (`dh_density_tbl` below; methodology Section 9) |
| | `method` | code | | `ARCH`, or `ARCH-WAX` where the core comes from a porous weathering zone (leached or oxide) and was wax-coated before weighing; the choice follows the rock, not the measured density |
| `seqcu` | `sample_id` | text | | Routine sample (oxide, leached and supergene rock only) |
| | `cu_t_pct`, `cu_as_pct`, `cu_cn_pct` | number | % | Total, acid-soluble and cyanide-soluble copper; `cu_as + cu_cn <= cu_t` |
| `multielement` | `sample_id` | text | | Routine sample |
| | `mo_ppm`, `s_pct` | number | ppm, % | Molybdenum and sulphur |
| `qc` | `sample_id`, `batch_id` | text | | QC insert and its batch; the id comes from the same ticket book as the routine samples (blind). The inserts stay in this table and not in `result` (TD-033) |
| | `qc_type` | code | | `crm`, `blank`, `duplicate` |
| | `duplicate_type` | code | | `field`, `coarse` (crusher reject) or `pulp` (duplicates only; each type has its own HARD limit) |
| | `crm_id` | text | | Reference material (CRM rows) |
| | `parent_sample_id` | text | | Original sample (duplicates) |
| | `preceding_sample_id` | text | | Sample that went through the lab before (blank contamination check) |
| | `cu_pct`, `au_ppm` | number | %, g/t | Result |
| `crm` | `crm_id` | text | | `CRM-L`, `CRM-M`, `CRM-H` (fictional values) |
| | `cu_cert`, `cu_sd`, `au_cert`, `au_sd` | number | %, g/t | Certified value and standard deviation |
| `manifest.json` | | json | | Seed, counts and locations of every injected defect |
| `truth/true_log.csv` (git-ignored) | `hole_id, from_m, to_m, lith_code, weathering, alt_code` | table | | The true logs, before the logging errors; only used to judge the model |
| `truth/true_field.npz` (git-ignored) | `x`, `y`, `z`, `cu_pct`, `au_ppm`, ... | arrays | | True grade field on a regular grid; only used to judge results |

Detection limits: Cu 0.001 %, Au 0.005 g/t.

## 2. Processed tables (`data/processed/`, git-ignored)

| File | Fields |
|---|---|
| `curated/*.csv` | The **frozen modelling extract**: the tables above after curation, plus `extract_manifest.json` (extract name `BH-extract-<date>-v<n>-<hash>`, cut-off date, SHA-256 of every table, query counts). `assay.csv` is the flat view of the best values: it gains `cu_result_id, au_result_id, cu_source, au_source` (`original` or `reassay`: the result each value comes from) and `cu_flag, au_flag` (`ok`, `below_detection`, `missing`, `sentinel`, `quarantined`) because a curated below-detection value (half the limit) is no longer distinguishable from a measured one, and `qc_status` (`accepted`, `failed_batch`, `blank_adjacent`); `collar.csv` holds the derived `x_mine, y_mine, z_rl` next to the delivered position, the geoid undulation `geoid_n_m` and `survey_confidence` (`HIGH`, `LOW`); `sample.csv`, `dispatch.csv` and `result.csv` are the store tables (`result.csv` adds `value_flag`, `qc_status` and holds the treated numeric `value`; the re-assay results of a failed batch are treated like the original ones), `best_value.csv` (`sample_id, element, value, value_flag, result_id, result_type, rule`; `rule` is `accepted_reassay`, `original` or `no_usable_result`) is the priority rule applied. `survey.csv` holds the mine-grid `azimuth`, the reading as delivered (`azimuth_raw`, `north_ref_raw`) and `source` (`measured`, `planned`). Sampled intervals are never trimmed or merged and no value is interpolated. This is the database that `pgm gis` publishes |
| `composites.csv` | `hole_id, from_m, to_m` (4 m), `domain` (`<LITH>-<WEATH>`), `x, y, z` (mine grid, interval midpoint), `cu_pct, au_ppm` (length-weighted; below-detection at half the limit), `cu_capped_pct, au_capped_ppm` (99.5th-percentile display caps, not used by the estimate), `cu_length_m, au_length_m` (assayed length) |
| `cap_thresholds.csv` | Display cap per composite domain and element (99.5th percentile) behind `cu_capped_pct` and `au_capped_ppm`. The estimate does **not** use it: `pgm estimate` applies its own evidence-based top-cut per estimation domain (`estimation/top_cut.csv`; TD-016) |
| `composite_rejected_holes.csv` | Holes that could not be composited and why |
| `surface/soil.csv`, `rockchip.csv`, `mag_points.csv` | Synthetic surface surveys (mine grid) |

## 3. Pipeline reports and tables (`outputs/`, git-ignored)

| File | Content |
|---|---|
| `validation/issues.csv` | `defect_type, severity, table, hole_id, key, message` |
| `curation/curation_log.csv` | `rule, table, hole_id, key, detail` |
| `curation/queries.csv` | The query register: `query_id, raised_on, rule, table, hole_id, key, description, owner, status, treatment_in_extract` (owner: `survey`, `laboratory`, `project_geologist`, `database_manager`; status `open` or `closed`) |
| `curation/excluded_holes.csv` | `hole_id, reason` |
| `qaqc/qaqc_summary.json` | Flagged batches, contaminated blanks, CRM mislabels, HARD percentile and pass fraction per duplicate type, moving-average bias per CRM |
| `qaqc/reassay_requests.csv` | The re-assay request list: `sample_id, hole_id, from_m, to_m, batch_id, reason, detail` (`failed_batch` or `blank_adjacent`) |
| `qaqc/umpire_cu_pct.png`, `umpire_au_ppm.png` | Umpire check charts: umpire against original (log scale, 1:1 and RMA line) and the HARD plot; the paired statistics and the verdict are in `qaqc_summary.json` (`umpire`) and in the section "Umpire check" of `qaqc_actions.md` |
| `curation/reassay_effect.csv` | One row per sample and element whose value comes from an accepted re-assay: `sample_id, hole_id, from_m, to_m, element, original_batch, reason, original_value, reassay_value, change, change_pct, reassay_batch` (the change is against the original as reported, after value repair and before any quarantine) |
| `qaqc/batch_impact.csv` | Impact analysis per failed batch: samples, metres, holes, mean grades, CRM bias, metal overstated, share of all metres |
| `model/block_model.csv` | In-ground blocks, see section 4 |
| `model/model_validation.json` | Agreement with the logs, hold-out and accuracy against the true geometry |
| `estimation/domain_statistics.csv` | `domain, element, n, n_holes, cap, raw_mean, capped_mean, capped_std, capped_cv, capped_max, declustered_mean, naive_mean, cell_size_m` |
| `estimation/top_cut.csv` | `domain, element, n, cv_raw, top_decile_metal, top_percentile_metal, log_probability_departure, cap, samples_cut, metal_removed_pct, cv_capped, reason`: the top-cut decision per estimation domain and element |
| `estimation/contact_profile.csv` | `element, distance_from_m, distance_to_m, n, mean`: grade against signed along-hole distance to the POR_HYP / HALO_HYP contact (negative in POR_HYP); the decision is in `contact_report.md` |
| `estimation/kna.csv` | `stage, parent_size_m, discretisation, min_samples, max_samples, n_test, n_estimated, slope_mean, slope_median, kriging_efficiency_mean, sk_mean_weight_mean, negative_weight_mean, block_variance_change, chosen`: kriging neighbourhood analysis |
| `estimation/variograms/variogram_models.csv` | `domain, element, borrowed_from, n_samples, sample_variance, nugget, nugget_standardised, nugget_source, structure, kind, sill, range_major_m, range_semi_major_m, range_minor_m, major_trend_plunge, semi_major_trend_plunge, minor_trend_plunge, zonal_axes, azimuth_deg, plunge_deg, rotation_deg, dip_deg, dip_azimuth_deg, pitch_deg, frame_azimuth_deg, frame_plunge_deg, frame_rotation_deg, frame_ranges_m, unfolded, acceptance, worst_misfit`. Each structure in its **principal form** (spec 005 AC94, ADR-0030): ranges ordered major >= semi-major >= minor, each axis as trend / plunge (`TTT/PP`), the structure's own azimuth / plunge / rotation and dip / dip azimuth / pitch; `zonal_axes` names a zonal axis, whose range is the finite cap `zonal_range_m`. `frame_*` give the shared fitting frame (ranges along its axes 1 / 2 / 3). A borrowed model (`borrowed_from` set) keeps the donor's shape, with nugget and sills rescaled to the borrower's own variance (ADR-0017); its `acceptance` is the donor's |
| `estimation/variograms/variogram_export.csv`, `variogram_export.md` | One row per model in the fields of a Datamine variogram model file (`VREFNUM, VANGLE1-3, VAXIS1-3, NUGGET, STn, STnPAR1-4`; one rotation per model, the dominant structure's axes as Y major, X semi-major, Z minor), plus the trend / plunge of each axis, the dip, dip azimuth and pitch of its plane, the dominant structure and whether another structure ranks its axes differently. The `.md` states the conventions and which package convention was verified against official documentation (Datamine) and which was not (Leapfrog Edge, Isatis) |
| `estimation/validation.json` | `mean_checks` (`ok_mean`, `nn_mean`, `ok_vs_nn`, `passed`, `gated`, cell-declustered diagnostic), `truth` (errors of OK, NN and IDW against the true grade averaged at the support of the estimate, the parent cell: `rmse`, `bias`, `mae`, `correlation`), `ok_beats_nn`, `cross_validation` (leave-one-hole-out per domain and element: `bias`, `rmse`, `slope`, `correlation`), `negative_estimates` |
| `estimation/resource_statement.csv` | `met_domain, class, tonnes, cu_pct, au_gpt, cueq_pct, nsr_usd_t, cu_kt, au_koz`: the illustrative statement, inside the RPEEE pit shell and above the NSR cut-off, per metallurgical domain and class (unrounded; the report rounds) |
| `estimation/resource_report.md` | The illustrative report: statement, economics, the **density by estimation domain** table (measurements, mean, measured or assumed) and the unconstrained sensitivity |
| `estimation/resource_table.csv` | `domain, class, cutoff_cu_pct, tonnes, cu_pct, au_gpt, cueq_pct, cu_kt, au_koz`: the unconstrained sensitivity by Cu cut-off (illustrative, not the statement) |
| `estimation/grade_tonnage.csv` | `cutoff_cu_pct, tonnes, cu_pct, au_gpt` |
| `targets/targets.csv` | `rank, target_id, easting, northing` (UTM), `area_ha, mean_score, max_score, rationale` |
| `interop/` | One folder per exchange format and `interop_report.md` with the round-trip errors; `constraints/` (permit, forest, spatial plan, river buffer, neighbouring IUP and targets in the mine grid as DXF, OMF, GOCAD PLine and Surpac-style strings, with `constraints.json`), `dtm/` (TIN as TSurf, DXF and OMF; ASCII grid with `dtm.asc.json`; `dtm.json`), `mine_grid/` (a copy of the definition in `gis/mine_grid/`) and `mine_grid_report.md` (`pgm minegrid`, ADR-0029) |

## 4. Block model (`outputs/model/block_model.csv`)

One row per in-ground block of 10 x 10 x 10 m (default configuration), centroid and size as in
Leapfrog, Micromine, Datamine and Surpac imports; axis-aligned in the mine grid.

| Field | Unit | Description |
|---|---|---|
| `xc, yc, zc` | m | Block centroid (mine grid, `zc` = RL) |
| `dx, dy, dz` | m | Block size |
| `lith`, `lith_code` | code | `AND` 0, `VCL` 1, `POR` 2, `DYK` 3 |
| `weath`, `weath_code` | code | `LCH` 0, `OXD` 1, `SUP` 2, `HYP` 3 |
| `domain_code` | | `lith_code * 4 + weath_code` |
| `cu_ok`, `au_ok` | %, g/t | Ordinary kriging estimate at block support (empty where not estimated) |
| `cu_kvar`, `au_kvar` | | Kriging variance |
| `cu_slope`, `au_slope` | | Slope of regression (Vann et al., 2003) |
| `n_samples`, `n_holes` | | Composites and holes used |
| `hole_dist_m` | m | Mean distance to the nearest composite of the three nearest holes |
| `class_code` | | 0 Unclassified, 1 Inferred, 2 Indicated, 3 Measured (illustrative rules, ADR-0030) |
| `est_domain` | | Index of `POR_HYP, HALO_PROX, HALO_HYP, SUPERGENE, OXIDE, LEACHED, WASTE` |
| `below_data_m` | m | Vertical distance below the deepest composite of the block's domain within the search reach |
| `cu_ke` | | Cu kriging efficiency, (BV - KV) / BV, at the support of the estimate |
| `nearest_m` | m | 3D distance from the parent cell to the nearest composite of its estimate (unfolded frame for a sheet) |
| `range_ratio` | | Distance to the nearest composite in the metric of the domain's first-structure Cu variogram ellipsoid (1 = on its surface; two thirds of the ranges for a single-structure model) |

## 5. Project GeoPackage (`outputs/gis/porphyry_geomodel.gpkg`)

Every layer has a row in `meta_layer` (`layer_name, title, source, crs_epsg, created, synthetic,
license, geometry_type, n_features`); `n_features` holds the count of each layer on the run that wrote it.

The drillhole layers and tables hold the **curated** database (all 120 holes: the two holes
without a survey are kept with their planned orientation and `survey_confidence = LOW`), never the raw one. `pgm gis` reads `data/processed/curated/` and stops
with an instruction to run `pgm curate` when that folder is missing.

| Layer | Geometry | EPSG | Fields |
|---|---|---:|---|
| `dh_collar_pt3d` | Point Z | 9490 | `hole_id, hole_type, x_mine, y_mine, rl_m, elevation_m, max_depth_m, drilled_on, precollar_m, plan_azimuth_deg, plan_dip_deg, survey_confidence, survey_method, easting, northing, ellipsoidal_height_m, geoid_n_m, epoch, accuracy_m, accuracy_v_m`; X and Y are the delivered SRGI2013 position, Z is `elevation_m` (orthometric height above EGM2008, after curation) |
| `dh_trace_ln3d` | LineString Z | 9490 | `hole_id, max_depth_m, n_assays` |
| `dh_composite_pt3d` | Point Z | 9490 | `hole_id, from_m, to_m, domain, cu_pct, au_ppm, cu_capped_pct, au_capped_ppm` |
| `dh_legacycollar_pt` | Point | 9490 | `hole_id, easting_legacy, northing_legacy, datum_shift_m, operation, operation_accuracy_m` |
| `dh_sample_tbl` | table | | `sample_id, hole_id, from_m, to_m, sample_status`: one row per physical sample interval |
| `dh_dispatch_tbl` | table | | `sample_id, batch_id, laboratory, lab_method, dispatched_on`: a sample sent to a laboratory batch |
| `dh_result_tbl` | table | | `result_id, sample_id, element, value, value_flag, unit, detection_limit, method, batch_id, certificate_no, result_type, received_on, reported_on, qc_status`: one row per analysis (original, re-assay, umpire, duplicate); `value` is empty unless `value_flag` is `ok` or `below_detection` |
| `dh_assay_tbl` | table | | The flat **best-value export** of the store, one row per sample: `sample_id, hole_id, from_m, to_m, cu_pct, au_ppm, cu_flag, au_flag, batch_id, lab_method, certificate_no, received_on, reported_on, sample_status, qc_status, cu_dl_pct, au_dl_ppm, cu_unit, au_unit, laboratory, cu_source, au_source` (`cu_source` and `au_source`: `original` or `reassay`, the result the value comes from; `flag`: `ok`, `below_detection`, `sentinel`, `missing`, `quarantined`). **Assumed values (the generator writes none of them):** `cu_dl_pct` and `au_dl_ppm` are the detection limits the curation step applies (`qaqc.detection_limits`, 0.001 % Cu and 0.005 g/t Au by default), the same for every row; `cu_unit` is `pct` and `au_unit` is `ppm` (the domain convention: Cu in percent, Au in g/t, which is ppm); `laboratory` is the text before the first dash of `certificate_no` (the generator writes `LFN-<year>-<n>`, so `LFN`), empty when the certificate number is empty. A real database stores the laboratory's own limit and unit per result |
| `dh_lithology_tbl` | table | | `hole_id, from_m, to_m, lith_code, weathering` |
| `dh_survey_tbl` | table | | `hole_id, depth_m, azimuth_deg` (mine grid), `dip_deg, source, instrument, north_ref, azimuth_raw_deg` (as read), `survey_date, declination_deg, mag_field_nt, mag_dip_deg` |
| `dh_alteration_tbl` | table | | `hole_id, from_m, to_m, alt_code` |
| `dh_recovery_tbl` | table | | `hole_id, from_m, to_m, recovery_pct, rqd_pct` |
| `dh_density_tbl` | table | | `hole_id, from_m, to_m, density_t_m3, method`. Used for tonnage: each measurement takes the estimation domain of the logged interval at its midpoint, and the mean per domain replaces the assumed density where the domain has at least `estimation.resource.density_min_measurements` (default 30) measurements (`domain/density.py`) |
| `dh_seqcu_tbl` | table | | `sample_id, cu_t_pct, cu_as_pct, cu_cn_pct` |
| `dh_multielement_tbl` | table | | `sample_id, mo_ppm, s_pct` |
| `dh_crm_tbl` | table | | `crm_id, cu_cert, cu_sd, au_cert, au_sd`: certified reference materials |
| `dh_qc_tbl` | table | | `sample_id, batch_id, qc_type, duplicate_type, crm_id, parent_sample_id, preceding_sample_id, cu_pct, au_ppm`: CRM, blank and duplicate inserts with the laboratory result |
| `dh_query_tbl` | table | | `query_id, raised_on, rule_name, table_name, hole_id, record_key, description, owner, status, treatment_in_extract`: the curation query register (`queries.csv`) |
| `dh_extract_tbl` | table | | `extract_name, version, extract_date, sha256, n_holes, n_assays, n_low_confidence_holes`: the frozen extract (`extract_manifest.json`) |
| `dh_extract_table_tbl` | table | | `extract_name, table_file, sha256`: the SHA-256 of every table file of the extract |
| `geochem_soil_pt` | Point | 9490 | `sample_id, sample_type, collected_on, x_mine, y_mine, elevation_m, cu_ppm, au_ppb, mo_ppm, as_ppm, pb_ppm, zn_ppm` |
| `geochem_rockchip_pt` | Point | 9490 | as soil plus `lith_code, alteration, weathering` |
| `geophys_mag_pt` | Point | 9490 | `line_id, station_id, x_mine, y_mine, tmi_nt` (synthetic residual total field, forward-modelled for induced magnetisation in the site's WMM-2025 field, inclination -18.999 deg and 42080 nT: a dipole, not reduced to the pole) |
| `bm_block_pt3d` | Point Z | 9490 | `block_id, x_mine, y_mine, rl_m, lith, weath, domain, cu_ok_pct, au_ok_ppm, class_name`: classified blocks with Cu >= 0.1 %, every second block along each axis (a 20 m grid), Z = elevation |
| `bm_cu_contour_ln` | LineString | 9490 | `level_pct` (0.2, 0.3, 0.4), `elevation_m, rl_m`: contours of the kriged Cu on horizontal slices every 100 m |
| `bm_pit_shell_pl` | MultiPolygon | 9490 | `shell_id` (`UNCONSTRAINED`, `CONSTRAINED`), `label, constraints_applied, n_columns, area_ha, floor_elev_m, outside_permit_ha, protection_forest_ha, river_buffer_ha, neighbour_permit_ha`: plan footprint of the illustrative RPEEE pit shells of `pgm report` (the pit columns with rock in each shell) and its geodesic overlap with every constraint layer, applied or not (spec 005 AC86, ADR-0027). Not a pit design |
| `bm_pit_floor_pl3d` | Polygon Z | 9490 | `shell_id, column_no, floor_elev_m`: the stepped floor of each shell, one square per pit column at the bottom of its lowest bench of rock, Z = elevation. A drawing aid, not loaded into PostGIS |
| `geol_section_ln` | LineString | 9490 | `section_id, length_m`: three section lines perpendicular to the stock elongation |
| `geol_stock_footprint_pl` | Polygon | 9490 | `surface, area_m2`: plan footprint of the stock surface read back from GOCAD TSurf (UC-5) |
| `geol_stock_contour_ln` | LineString | 9490 | `surface, elevation_m, rl_m`: 20 m contours of the same surface |
| `geol_stock_tin_pl3d` | Polygon Z | 9490 | `surface, triangle_no, area_m2`: the stock contact surface of the geological model as one 3D triangle per row, Z = elevation; the surface that the PostGIS function `composites_near_stock` measures to |
| `target_drill_pl` | Polygon | 9490 | `target_id, rank, score, max_score, area_ha, rationale` |
| `permit_boundary_pl` | Polygon | 9490 | `permit_id, n_vertices, area_ha_geodesic, area_ha_planar, perimeter_m` |
| `permit_vertex_pt` | Point | 9490 | `permit_id, vertex_no, easting_utm, northing_utm, lon_dms, lat_dms` |
| `land_forest_pl` | Polygon | 9490 | `zone_id, code, name, area_ha, overlap_ha_permit, ppkh_status`: synthetic forest-area status with a forest-area use approval (PPKH) case; protection forest coded `OPEN_PIT_PROHIBITED` |
| `land_spatialplan_pl` | Polygon | 9490 | `zone_id, code, name, area_ha, overlap_ha_permit`: synthetic spatial-plan (RTRW-style) zoning |
| `land_neighbourpermit_pl` | Polygon | 9490 | `zone_id, code, name, area_ha, overlap_ha_permit`: synthetic neighbouring permit |
| `land_parcel_pl` | Polygon | 9490 | `zone_id, code, name, holder_type, source_epsg, area_ha, overlap_ha_permit`: synthetic parcels quoted on TM-3 (EPSG:23837), reprojected |
| `permit_overlap_tbl` | table | | `category, class_code, class_name, status, overlap_ha, pct_of_permit, note`: hectares of the permit per overlay class |
| `ref_porphyry_deposit_pt` | Point | 4326 | `deposit_id, name, country, province, subtype, age_my, tonnage_mt, cu_pct, mo_pct, au_gpt, ag_gpt` (USGS OFR 2008-1155, South-East Asia; public data, `synthetic = 0`) |
| `field_outcrop_pt` | Point | 9490 | `obs_id, observed_on, geologist, lith_code, alteration, weathering, strike_deg, dip_deg, notes` |
| `field_rockchip_pt` | Point | 9490 | `sample_id, sample_type, observed_on, geologist, lith_code, alteration, mineralisation, notes` |
| `field_soil_pt` | Point | 9490 | `sample_id, sample_type, observed_on, geologist, depth_cm, horizon, notes` |

Rasters in `outputs/gis/` (one band, CRS EPSG:9490): `geophys_mag_tmi.tif` (gridded magnetics, nT),
`geophys_mag_as.tif` (analytic signal, nT/m) and `geophys_mag_tilt.tif` (tilt derivative, degrees), both computed from it,
`target_prospectivity.tif` (fuzzy prospectivity 0 to 1) and four `target_evidence_*.tif` evidence
layers. Web exports `outputs/gis/web/<layer>_wgs84.geojson` are EPSG:4326, RFC 7946.

## 6. Code lists (`src/porphyry_geomodel/standards/*.csv`)

| List | Codes |
|---|---|
| lithology | `AND` andesite lava, `VCL` volcaniclastic, `POR` diorite porphyry stock, `PO2` late low-grade porphyry phase, `BRX` hydrothermal breccia, `DYK` late barren dyke |
| weathering | `LCH` leached cap, `OXD` oxide, `SUP` supergene, `HYP` hypogene |
| alteration | `POT` potassic, `PHY` phyllic, `PRO` propylitic, `ARG` argillic, `SIL` silicic, `UNA` unaltered |
| sample type | `SOIL`, `ROCK_CHIP`, `CORE`, `CHANNEL` |
| QC type | `crm`, `blank`, `duplicate` (duplicate type: `field`, `coarse`, `pulp`) |
| result type | `original`, `reassay`, `umpire`, `duplicate` (ADR-0031) |
| hole type | `DD`, `RC`, `RCD` (RC pre-collar with a diamond tail) |
| confidence | `HIGH`, `MED`, `LOW` |
| forest function | `HK`, `HL`, `HPT`, `HP`, `HPK`, `APL` |
| forest-area use approval (PPKH) status | `NOT_REQUIRED`, `REQUIRED_NOT_HELD`, `APPROVED_SYNTHETIC`, `OPEN_PIT_PROHIBITED` (protection forest: UU 41/1999 Pasal 38(4); underground mining only, under a PPKH) |
| collar survey method | `RTK_GNSS`, `DGPS`, `STATIC_GNSS`, `TOTAL_STATION`, `HANDHELD_GPS` (the generator writes the first two) |
| downhole survey instrument | `MAG_SS`, `MAG_MS`, `GYRO_NS`, `PLAN` (planned orientation, no instrument) |
| north reference | `MAG`, `TRUE`, `GRID`, `MINE` |
| spatial-plan zone | `MIN`, `PLANT`, `PROT`, `SETTLE` |
| parcel holder | `COMMUNITY`, `PLANTATION_LEASE` |
| estimation domain | `POR_HYP`, `HALO_PROX`, `HALO_HYP`, `SUPERGENE`, `OXIDE`, `LEACHED`, `WASTE` (dyke, not estimated) |
| resource class (illustrative) | `Indicated`, `Inferred`; `Measured` is never assigned |

## 7. PostGIS (`sql/postgis/`)

`schema.sql` creates schema `geodb`: one table per layer of the table in section 5 that is loaded (the
list is `LOAD_ORDER` in `infrastructure/postgis_layers.py`) with the same name and columns plus a
`geom` column (EPSG:9490) and the code-list tables `std_*` (loaded from `standards/*.csv`).
Integrity is enforced by the database:

- `CHECK (from_m < to_m)`, foreign keys to the collar, the sample and the code lists, and an
  exclusion constraint that forbids overlapping intervals of a hole in five tables: lithology,
  sample, alteration, core run (`dh_recovery_tbl`) and density.
- Status and flag columns are `CHECK` lists or foreign keys to a code table: the assay flags,
  `sample_status` and `qc_status`, the survey `source` (`measured`, `planned`, and the curated
  `azimuth_interpolated` and `azimuth_planned` of a magnetite-disturbed station), the density
  `method`, the QC type, the survey confidence, the collar survey method, the survey instrument
  and north reference, the forest function, the PPKH status (including `OPEN_PIT_PROHIBITED`),
  the plan zone and the parcel holder.
- Collars are `PointZ`: X and Y are the delivered SRGI2013 fix, Z is the orthometric
  `elevation_m` after curation, with `CHECK (abs(ST_Z(geom) - elevation_m) < 0.01)`. That is the
  vertical datum of every other 3D layer, so a collar sits on its trace; `rl_m` (H + 1000 m) and
  the delivered `ellipsoidal_height_m` and `geoid_n_m` are attributes (ADR-0026). Composites and
  the stock TIN are `PointZ` and `PolygonZ`.
- The assay store (ADR-0031) is three tables: `dh_sample_tbl` (primary key `sample_id`, interval constraints), `dh_dispatch_tbl` (primary key `sample_id, batch_id`, foreign key to the sample) and `dh_result_tbl` (primary key `result_id`; a composite foreign key `(sample_id, batch_id)` to the dispatch, so a result cannot exist without the batch the sample was sent to; `result_type` is a foreign key to `std_result_type`; `CHECK` lists on element, value flag, unit and `qc_status`; the unit must follow the element, `pct` for Cu and `ppm` for Au; detection limits are positive, values are not negative; a partial unique index allows one `original` result per sample and element). The GeoPackage table `dh_assay_tbl` is not loaded: the view `v_assay` replaces it.
- The `+towgs84=0,0,0,0,0,0,0` term of the EPSG:9490 row in `spatial_ref_sys` is stated, with the
  reason, in the comment of `schema.sql` (the same null step the pipeline takes).

`audit.sql` adds `created_at, created_by, updated_at, updated_by` to every table and a trigger that
sets them (`created_by` and `updated_by` are `current_user`; a client cannot write them).
`functions.sql` and `views.sql` hold the spatial and QA/QC queries, each tested against the Python
pipeline in `tests/integration/gis/test_postgis_spatial.py`:

| Object | Returns | Tested against (tolerance) |
|---|---|---|
| `v_permit_overlap_zone` | hectares of the permit inside each overlay zone | `overlap_ha_permit` of the land layers (0.01 ha) |
| `v_permit_overlap_class` | the same per class and PPKH status, with the part of the permit outside every forest zone (`APL`) and plan zone (`NONE`) | `permit_overlap_tbl` (0.01 ha) |
| `pit_shell_overlap(only_shell)`, `v_pit_shell_overlap` | per pit shell and constraint layer: hectares of the footprint outside the permit, or inside the protection forest (`OPEN_PIT_PROHIBITED`), the river buffer (plan code `PROT`) or the neighbouring permit; the CI job loads two stand-in shells over the permit because it does not run the resource report | the overlap columns of `bm_pit_shell_pl` (0.01 ha) |
| `v_collar_outside_permit` | collars whose position is not covered by the permit polygon | shapely `covers`, as the validator rule (exact) |
| `composites_near_stock(max_m, surface)` | composites within a 3D distance of the stock TIN, with the distance. The distance is unsigned and measured to the contact surface, not to a solid. The TIN is the stock contact of the geological model of the same run, built with the fault interpreted from the data (ADR-0024); the CI job loads a stand-in dome because it does not run GemPy | a numpy point-to-triangle distance (1e-3 m) |
| `v_best_value` | one row per sample and element: the chosen `result_id`, `value`, `flag`, `result_type` and the `rule` (`accepted_reassay`, `original`, `no_usable_result`), the priority rule of `domain/assay_store.py` in SQL | `best_values()` applied to the loaded results: the exact set of chosen result ids, values within 1e-9, and constructed samples for every branch of the rule |
| `v_assay` | the wide form: one row per sample with the best Cu and Au, their flags, result ids and sources, and the batch of the original analysis | the published `dh_assay_tbl` (the stored 5 decimals) |
| `qc_failures_by_batch(...)`, `v_qc_failures_by_batch` | per batch: CRM inserts, failures, consecutive warnings, mislabels, contaminated blanks, failed or not | `assess_batches` of `domain/qaqc_actions.py` (exact) |

`roles.sql` creates two `NOLOGIN` group roles and no password: `geodb_reader` (SELECT on all tables and
views) and `geodb_editor` (reader plus INSERT, UPDATE and DELETE on the data tables; the `std_*` code
tables stay read-only). Logins and passwords are created by the database administrator outside the
repository and joined to a group.

PostGIS is verified in CI only (`docs/limitations.md`); because SQLite does not enforce these rules,
`tests/integration/gis/test_constraint_parity.py` reads the primary keys, `NOT NULL` columns,
precisions, foreign keys, geometry types and every `CHECK` expression from the DDL and tests the
published layers against them without a database (the exclusion constraints are mirrored by hand).
