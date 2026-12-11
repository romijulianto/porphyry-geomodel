-- Geoscience database schema (PostGIS 3). One schema for all stores: every table below has the
-- same name and columns as the GeoPackage layer of the same name (naming standard
-- <theme>_<subject>_<geom>). Synthetic data, fictional location. Projected CRS: EPSG:9490 (SRGI2013 / UTM zone 50S).
--
-- Integrity is enforced by the database, not by convention:
--   * CHECK (from_m < to_m)
--   * foreign keys to the collar and to the code lists; CHECK lists for status and flag columns
--   * an EXCLUDE constraint that forbids overlapping intervals of one hole
--     (lithology, sample, alteration, core-run and density tables)
--   * geometry type and SRID per column (collars, composites and the stock TIN carry Z)
-- Rules for the DDL (tests/integration/gis/test_constraint_parity.py reads this file): one CHECK per
-- line, a REFERENCES clause before the first comma of its line, and only the column types text,
-- integer, date, numeric(p, s) and geometry(type, srid). Audit columns, triggers, views, functions
-- and roles are in audit.sql, functions.sql, views.sql and roles.sql, applied in that order after
-- this file by PostgisLoader.create_schema().
-- Run: psql -f sql/postgis/schema.sql   (or PostgisLoader.create_schema())

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS geodb;
SET search_path TO geodb, public;

-- EPSG:9490 was added to the EPSG registry after many PostGIS builds were made: register it when
-- the build does not know it. The definition is the EPSG one (read from the PROJ database) with one
-- addition: the datum step to WGS 84 is stated (+towgs84=0,0,0,0,0,0,0, TOWGS84[0,...] in the WKT)
-- instead of left implicit.
--
-- Why a null step: SRGI2013 uses the WGS 84 ellipsoid and is realised at epoch 2012.0 on the ITRF
-- frame that WGS 84 follows, so the difference is plate motion over time, which a seven-parameter
-- shift cannot express. This is the step that the pipeline itself takes: PyprojCrsChain
-- .utm_to_geographic moves from UTM to SRGI2013 longitude and latitude without a datum shift, and
-- the overlap hectares of the pipeline are measured on those. tests/integration/gis/
-- test_constraint_parity.py checks that pyproj, given the string below, gives those coordinates.
-- pyproj 3.8.0 with PROJ 9.8.1 would instead route EPSG:9490 to EPSG:4326 through DGN95 (stated
-- accuracy 1.2 m) and move a point at the site by about 0.2 m; areas are not sensitive to that,
-- coordinates are. Without this row (a build that knows EPSG:9490 keeps its own) ST_Transform to
-- 4326 follows whatever that build says.
INSERT INTO public.spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text)
SELECT 9490, 'EPSG', 9490,
       'PROJCS["SRGI2013 / UTM zone 50S",GEOGCS["SRGI2013",DATUM["Sistem_Referensi_Geospasial_Indonesia_2013",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],TOWGS84[0,0,0,0,0,0,0],AUTHORITY["EPSG","1293"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","9470"]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",117],PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],PARAMETER["false_northing",10000000],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],AUTHORITY["EPSG","9490"]]',
       '+proj=utm +zone=50 +south +ellps=WGS84 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'
WHERE NOT EXISTS (SELECT 1 FROM public.spatial_ref_sys WHERE srid = 9490);

-- Code lists (loaded from src/porphyry_geomodel/standards/*.csv) ------------------------------
CREATE TABLE IF NOT EXISTS std_lithology   (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_weathering  (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_alteration  (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_sample_type (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_hole_type   (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_qc_type     (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_confidence  (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_forest_function (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_ppkh_status (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_plan_zone   (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_parcel_holder (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_survey_method (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_north_ref   (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_survey_instrument (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_result_type (code text PRIMARY KEY, description text NOT NULL);

-- Drillholes -----------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dh_collar_pt3d (
    hole_id       text PRIMARY KEY,
    hole_type     text NOT NULL REFERENCES std_hole_type (code),
    x_mine        numeric(10, 2) NOT NULL,
    y_mine        numeric(10, 2) NOT NULL,
    rl_m          numeric(8, 2)  NOT NULL,
    elevation_m   numeric(8, 2)  NOT NULL,
    max_depth_m   numeric(8, 2)  NOT NULL CHECK (max_depth_m > 0),
    drilled_on    date,
    precollar_m   numeric(8, 2)  NOT NULL,
    plan_azimuth_deg numeric(6, 2),
    plan_dip_deg  numeric(6, 2),
    survey_confidence text NOT NULL REFERENCES std_confidence (code),
    survey_method text REFERENCES std_survey_method (code),
    easting       numeric(12, 3),
    northing      numeric(12, 3),
    ellipsoidal_height_m numeric(9, 3),
    geoid_n_m     numeric(7, 3),
    epoch         numeric(9, 4),
    accuracy_m    numeric(6, 3) CHECK (accuracy_m IS NULL OR accuracy_m > 0),
    accuracy_v_m  numeric(6, 3) CHECK (accuracy_v_m IS NULL OR accuracy_v_m > 0),
    -- X, Y: the delivered SRGI2013 / UTM 50S fix (easting, northing) where there is one.
    -- Z: elevation_m, the orthometric height H above EGM2008 after curation, the same vertical
    -- datum as every other 3D layer (traces, composites, stock TIN); rl_m = H + 1000 m is kept
    -- as an attribute and ellipsoidal_height_m - geoid_n_m is the delivered H before curation.
    geom          geometry(PointZ, 9490) NOT NULL,
    CONSTRAINT ck_collar_z CHECK (abs(ST_Z(geom) - elevation_m) < 0.01)
);

CREATE TABLE IF NOT EXISTS dh_trace_ln3d (
    hole_id       text PRIMARY KEY REFERENCES dh_collar_pt3d (hole_id),
    max_depth_m   numeric(8, 2) NOT NULL CHECK (max_depth_m > 0),
    n_assays      integer NOT NULL CHECK (n_assays >= 0),
    geom          geometry(LineStringZ, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_survey_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    depth_m       numeric(8, 2) NOT NULL CHECK (depth_m >= 0),
    azimuth_deg   numeric(6, 2) NOT NULL CHECK (azimuth_deg >= 0 AND azimuth_deg < 360),
    dip_deg       numeric(6, 2) NOT NULL CHECK (dip_deg BETWEEN -90 AND 90),
    source        text NOT NULL CHECK (source IN ('measured', 'planned', 'azimuth_interpolated', 'azimuth_planned')),
    instrument    text REFERENCES std_survey_instrument (code),
    north_ref     text REFERENCES std_north_ref (code),
    azimuth_raw_deg numeric(6, 2) CHECK (azimuth_raw_deg IS NULL OR (azimuth_raw_deg >= 0 AND azimuth_raw_deg < 360)),
    survey_date   date,
    declination_deg numeric(6, 3),
    mag_field_nt  numeric(7, 0),
    mag_dip_deg   numeric(6, 2),
    PRIMARY KEY (hole_id, depth_m)
);

CREATE TABLE IF NOT EXISTS dh_lithology_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    lith_code     text NOT NULL REFERENCES std_lithology (code),
    weathering    text NOT NULL REFERENCES std_weathering (code),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_lithology_interval CHECK (from_m < to_m),
    CONSTRAINT ex_lithology_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

-- The normalised assay store (ADR-0033): sample -> dispatch -> result. One sample is one physical
-- interval; a dispatch sends it to a laboratory batch (more than once for a re-assay or an umpire
-- check); a result is one analysis of one element. v_best_value (views.sql) picks the value an
-- estimate uses, v_assay shows it per sample. Cu is in percent, Au in g/t (ppm).
CREATE TABLE IF NOT EXISTS dh_sample_tbl (
    sample_id     text PRIMARY KEY,
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    sample_status text NOT NULL CHECK (sample_status IN ('ASSAYED', 'NS')),
    CONSTRAINT ck_sample_interval CHECK (from_m < to_m),
    CONSTRAINT ex_sample_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_dispatch_tbl (
    sample_id     text NOT NULL REFERENCES dh_sample_tbl (sample_id),
    batch_id      text NOT NULL,
    laboratory    text NOT NULL,
    lab_method    text,
    dispatched_on date,
    PRIMARY KEY (sample_id, batch_id)
);

CREATE TABLE IF NOT EXISTS dh_result_tbl (
    result_id     text PRIMARY KEY,
    sample_id     text NOT NULL REFERENCES dh_sample_tbl (sample_id),
    element       text NOT NULL CHECK (element IN ('cu', 'au')),
    value         numeric(10, 5),
    value_flag    text NOT NULL CHECK (value_flag IN ('ok', 'below_detection', 'sentinel', 'missing', 'quarantined')),
    unit          text NOT NULL CHECK (unit IN ('pct', 'ppm', 'ppb')),
    detection_limit numeric(10, 5) NOT NULL CHECK (detection_limit > 0),
    method        text,
    batch_id      text NOT NULL,
    certificate_no text,
    result_type   text NOT NULL REFERENCES std_result_type (code),
    received_on   date,
    reported_on   date,
    qc_status     text NOT NULL CHECK (qc_status IN ('accepted', 'failed_batch', 'blank_adjacent')),
    CONSTRAINT ck_result_unit CHECK ((element = 'cu' AND unit = 'pct') OR (element = 'au' AND unit = 'ppm')),
    CONSTRAINT ck_result_value CHECK (value IS NULL OR value >= 0),
    CONSTRAINT fk_result_dispatch
        FOREIGN KEY (sample_id, batch_id) REFERENCES dh_dispatch_tbl (sample_id, batch_id)
);
-- A sample has one original result per element: a second one would make the best value ambiguous.
CREATE UNIQUE INDEX IF NOT EXISTS uq_result_one_original
    ON dh_result_tbl (sample_id, element) WHERE result_type = 'original';
CREATE INDEX IF NOT EXISTS ix_result_sample ON dh_result_tbl (sample_id, element);

CREATE TABLE IF NOT EXISTS dh_alteration_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    alt_code      text NOT NULL REFERENCES std_alteration (code),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_alteration_interval CHECK (from_m < to_m),
    CONSTRAINT ex_alteration_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_recovery_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    recovery_pct  numeric(6, 2) NOT NULL CHECK (recovery_pct BETWEEN 0 AND 100),
    rqd_pct       numeric(6, 2) NOT NULL CHECK (rqd_pct BETWEEN 0 AND 100),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_recovery_interval CHECK (from_m < to_m),
    CONSTRAINT ex_recovery_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_density_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    density_t_m3  numeric(6, 3) NOT NULL CHECK (density_t_m3 > 0),
    method        text NOT NULL CHECK (method IN ('ARCH', 'ARCH-WAX')),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_density_interval CHECK (from_m < to_m),
    CONSTRAINT ex_density_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_seqcu_tbl (
    sample_id     text PRIMARY KEY REFERENCES dh_sample_tbl (sample_id),
    cu_t_pct      numeric(10, 5) NOT NULL,
    cu_as_pct     numeric(10, 5) NOT NULL,
    cu_cn_pct     numeric(10, 5) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_multielement_tbl (
    sample_id     text PRIMARY KEY REFERENCES dh_sample_tbl (sample_id),
    mo_ppm        numeric(10, 3) NOT NULL,
    s_pct         numeric(10, 4) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_composite_pt3d (
    hole_id       text NOT NULL REFERENCES dh_collar_pt3d (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    domain        text NOT NULL,
    cu_pct        numeric(10, 5),
    au_ppm        numeric(10, 5),
    cu_capped_pct numeric(10, 5),
    au_capped_ppm numeric(10, 5),
    geom          geometry(PointZ, 9490) NOT NULL,
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_composite_interval CHECK (from_m < to_m)
);

CREATE TABLE IF NOT EXISTS dh_legacycollar_pt (
    hole_id              text PRIMARY KEY REFERENCES dh_collar_pt3d (hole_id),
    easting_legacy       numeric(12, 2) NOT NULL,
    northing_legacy      numeric(12, 2) NOT NULL,
    datum_shift_m        numeric(8, 2)  NOT NULL,
    operation            text NOT NULL,
    operation_accuracy_m numeric(6, 2)  NOT NULL,
    geom                 geometry(Point, 9490) NOT NULL
);

-- QA/QC and the curation register ---------------------------------------------------------------
-- QC inserts are not tied to a hole; parent_sample_id and preceding_sample_id may name a routine
-- sample of a hole that was excluded from the extract, so they are not foreign keys.
CREATE TABLE IF NOT EXISTS dh_crm_tbl (
    crm_id        text PRIMARY KEY,
    cu_cert       numeric(12, 6) NOT NULL CHECK (cu_cert > 0),
    cu_sd         numeric(12, 6) NOT NULL CHECK (cu_sd > 0),
    au_cert       numeric(12, 6) NOT NULL CHECK (au_cert > 0),
    au_sd         numeric(12, 6) NOT NULL CHECK (au_sd > 0)
);

CREATE TABLE IF NOT EXISTS dh_qc_tbl (
    sample_id     text PRIMARY KEY,
    batch_id      text NOT NULL,
    qc_type       text NOT NULL REFERENCES std_qc_type (code),
    duplicate_type text CHECK (duplicate_type IS NULL OR duplicate_type IN ('field', 'coarse', 'pulp')),
    crm_id        text REFERENCES dh_crm_tbl (crm_id),
    parent_sample_id text,
    preceding_sample_id text,
    cu_pct        numeric(10, 5),
    au_ppm        numeric(10, 5)
);

-- The query register of the curation step: one row per question raised to a data owner.
CREATE TABLE IF NOT EXISTS dh_query_tbl (
    query_id      text PRIMARY KEY,
    raised_on     date,
    rule_name     text NOT NULL,
    table_name    text NOT NULL,
    hole_id       text,
    record_key    text,
    description   text NOT NULL,
    owner         text NOT NULL CHECK (owner IN ('survey', 'laboratory', 'project_geologist', 'database_manager')),
    status        text NOT NULL CHECK (status IN ('open', 'closed')),
    treatment_in_extract text NOT NULL
);

-- Versions of the frozen modelling extract and the SHA-256 of each of its files (the manifest).
CREATE TABLE IF NOT EXISTS dh_extract_tbl (
    extract_name  text PRIMARY KEY,
    version       integer NOT NULL CHECK (version >= 1),
    extract_date  date,
    sha256        text NOT NULL CHECK (length(sha256) = 64),
    n_holes       integer NOT NULL CHECK (n_holes >= 0),
    n_assays      integer NOT NULL CHECK (n_assays >= 0),
    n_low_confidence_holes integer NOT NULL CHECK (n_low_confidence_holes >= 0)
);

CREATE TABLE IF NOT EXISTS dh_extract_table_tbl (
    extract_name  text NOT NULL REFERENCES dh_extract_tbl (extract_name),
    table_file    text NOT NULL,
    sha256        text NOT NULL CHECK (length(sha256) = 64),
    PRIMARY KEY (extract_name, table_file)
);

-- Surface geochemistry and geophysics -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS geochem_soil_pt (
    sample_id     text PRIMARY KEY,
    sample_type   text NOT NULL REFERENCES std_sample_type (code),
    collected_on  date NOT NULL,
    x_mine        numeric(10, 2) NOT NULL,
    y_mine        numeric(10, 2) NOT NULL,
    elevation_m   numeric(8, 2),
    cu_ppm        numeric(10, 3), au_ppb numeric(10, 3), mo_ppm numeric(10, 3),
    as_ppm        numeric(10, 3), pb_ppm numeric(10, 3), zn_ppm numeric(10, 3),
    geom          geometry(Point, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS geochem_rockchip_pt (
    sample_id     text PRIMARY KEY,
    sample_type   text NOT NULL REFERENCES std_sample_type (code),
    collected_on  date NOT NULL,
    x_mine        numeric(10, 2) NOT NULL,
    y_mine        numeric(10, 2) NOT NULL,
    elevation_m   numeric(8, 2),
    lith_code     text NOT NULL REFERENCES std_lithology (code),
    alteration    text NOT NULL REFERENCES std_alteration (code),
    weathering    text NOT NULL REFERENCES std_weathering (code),
    cu_ppm        numeric(10, 3), au_ppb numeric(10, 3), mo_ppm numeric(10, 3),
    as_ppm        numeric(10, 3), pb_ppm numeric(10, 3), zn_ppm numeric(10, 3),
    geom          geometry(Point, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS geophys_mag_pt (
    line_id       text NOT NULL,
    station_id    text PRIMARY KEY,
    x_mine        numeric(10, 2) NOT NULL,
    y_mine        numeric(10, 2) NOT NULL,
    tmi_nt        numeric(9, 2)  NOT NULL,
    geom          geometry(Point, 9490) NOT NULL
);

-- Permit, land status and the modelled stock ---------------------------------------------------
-- The overlays are synthetic and fictional. Hectares are geodesic (WGS 84 ellipsoid).
CREATE TABLE IF NOT EXISTS permit_boundary_pl (
    permit_id     text PRIMARY KEY,
    n_vertices    integer NOT NULL CHECK (n_vertices >= 3),
    area_ha_geodesic numeric(12, 3) NOT NULL CHECK (area_ha_geodesic > 0),
    area_ha_planar numeric(12, 3) NOT NULL CHECK (area_ha_planar > 0),
    perimeter_m   numeric(12, 1) NOT NULL CHECK (perimeter_m > 0),
    geom          geometry(Polygon, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS permit_vertex_pt (
    permit_id     text NOT NULL REFERENCES permit_boundary_pl (permit_id),
    vertex_no     integer NOT NULL CHECK (vertex_no >= 1),
    easting_utm   numeric(12, 2) NOT NULL,
    northing_utm  numeric(12, 2) NOT NULL,
    lon_dms       text NOT NULL,
    lat_dms       text NOT NULL,
    geom          geometry(Point, 9490) NOT NULL,
    PRIMARY KEY (permit_id, vertex_no)
);

CREATE TABLE IF NOT EXISTS land_forest_pl (
    zone_id       text PRIMARY KEY,
    code          text NOT NULL REFERENCES std_forest_function (code),
    name          text NOT NULL,
    area_ha       numeric(12, 3) NOT NULL CHECK (area_ha > 0),
    overlap_ha_permit numeric(12, 3) NOT NULL CHECK (overlap_ha_permit >= 0),
    ppkh_status   text NOT NULL REFERENCES std_ppkh_status (code),
    geom          geometry(Polygon, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS land_spatialplan_pl (
    zone_id       text PRIMARY KEY,
    code          text NOT NULL REFERENCES std_plan_zone (code),
    name          text NOT NULL,
    area_ha       numeric(12, 3) NOT NULL CHECK (area_ha > 0),
    overlap_ha_permit numeric(12, 3) NOT NULL CHECK (overlap_ha_permit >= 0),
    geom          geometry(Polygon, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS land_neighbourpermit_pl (
    zone_id       text PRIMARY KEY,
    code          text NOT NULL,
    name          text NOT NULL,
    area_ha       numeric(12, 3) NOT NULL CHECK (area_ha > 0),
    overlap_ha_permit numeric(12, 3) NOT NULL CHECK (overlap_ha_permit >= 0),
    geom          geometry(Polygon, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS land_parcel_pl (
    zone_id       text PRIMARY KEY,
    code          text NOT NULL,
    name          text NOT NULL,
    area_ha       numeric(12, 3) NOT NULL CHECK (area_ha > 0),
    overlap_ha_permit numeric(12, 3) NOT NULL CHECK (overlap_ha_permit >= 0),
    holder_type   text NOT NULL REFERENCES std_parcel_holder (code),
    source_epsg   integer NOT NULL,
    geom          geometry(Polygon, 9490) NOT NULL
);

-- Overlap of the permit with each class of overlay, as the pipeline computed it (the reference
-- that views.sql is tested against).
CREATE TABLE IF NOT EXISTS permit_overlap_tbl (
    category      text NOT NULL CHECK (category IN ('forest_area', 'spatial_plan', 'neighbour_permit', 'land_parcel')),
    class_code    text NOT NULL,
    class_name    text NOT NULL,
    status        text NOT NULL CHECK (status IN ('', 'NOT_REQUIRED', 'REQUIRED_NOT_HELD', 'APPROVED_SYNTHETIC', 'OPEN_PIT_PROHIBITED')),
    overlap_ha    numeric(12, 3) NOT NULL CHECK (overlap_ha >= 0),
    pct_of_permit numeric(6, 2) NOT NULL CHECK (pct_of_permit BETWEEN 0 AND 100),
    note          text NOT NULL,
    PRIMARY KEY (category, class_code, status)
);

-- The modelled stock contact as a triangulated surface (one triangle per row, Z = elevation).
-- A TIN is kept as separate PolygonZ rows so that the GeoPackage can hold the same layer and
-- ST_3DDistance, which measures to polygons, can use it. The mesh is a surface, not a closed solid.
CREATE TABLE IF NOT EXISTS geol_stock_tin_pl3d (
    surface       text NOT NULL,
    triangle_no   integer NOT NULL CHECK (triangle_no >= 1),
    area_m2       numeric(14, 2) NOT NULL CHECK (area_m2 > 0),
    geom          geometry(PolygonZ, 9490) NOT NULL,
    PRIMARY KEY (surface, triangle_no)
);

-- Plan footprints of the illustrative RPEEE pit shells (spec 005 AC86, ADR-0027): unconstrained
-- and constrained by the permit, protection forest, river buffer and neighbouring permit. The
-- overlap columns are the pipeline's geodesic hectares; v_pit_shell_overlap recomputes them.
CREATE TABLE IF NOT EXISTS bm_pit_shell_pl (
    shell_id      text PRIMARY KEY CHECK (shell_id IN ('UNCONSTRAINED', 'CONSTRAINED')),
    label         text NOT NULL,
    constraints_applied text NOT NULL,
    n_columns     integer NOT NULL CHECK (n_columns >= 1),
    area_ha       numeric(12, 3) NOT NULL CHECK (area_ha > 0),
    floor_elev_m  numeric(8, 2) NOT NULL,
    outside_permit_ha numeric(12, 3) NOT NULL CHECK (outside_permit_ha >= 0),
    protection_forest_ha numeric(12, 3) NOT NULL CHECK (protection_forest_ha >= 0),
    river_buffer_ha numeric(12, 3) NOT NULL CHECK (river_buffer_ha >= 0),
    neighbour_permit_ha numeric(12, 3) NOT NULL CHECK (neighbour_permit_ha >= 0),
    geom          geometry(MultiPolygon, 9490) NOT NULL
);

-- Spatial indexes ------------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_dh_collar_geom      ON dh_collar_pt3d      USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_dh_trace_geom       ON dh_trace_ln3d     USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_dh_composite_geom   ON dh_composite_pt3d USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geochem_soil_geom   ON geochem_soil_pt   USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geochem_rock_geom   ON geochem_rockchip_pt USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geophys_mag_geom    ON geophys_mag_pt    USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_permit_boundary_geom ON permit_boundary_pl USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_land_forest_geom    ON land_forest_pl    USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_land_plan_geom      ON land_spatialplan_pl USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_land_neighbour_geom ON land_neighbourpermit_pl USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_land_parcel_geom    ON land_parcel_pl    USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_bm_pit_shell_geom   ON bm_pit_shell_pl   USING gist (geom);
-- the nd operator class indexes the third dimension, which ST_3DDWithin and ST_3DDistance use
CREATE INDEX IF NOT EXISTS ix_stock_tin_geom      ON geol_stock_tin_pl3d USING gist (geom gist_geometry_ops_nd);
CREATE INDEX IF NOT EXISTS ix_dh_composite_geom_nd ON dh_composite_pt3d USING gist (geom gist_geometry_ops_nd);
