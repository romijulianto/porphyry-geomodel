-- Geoscience database schema (PostGIS 3). One schema for all stores: every table below has the
-- same name and columns as the GeoPackage layer of the same name (naming standard
-- <theme>_<subject>_<geom>). Synthetic data, fictional location. Projected CRS: EPSG:9490 (SRGI2013 / UTM zone 50S).
--
-- Interval integrity is enforced by the database, not by convention:
--   * CHECK (from_m < to_m)
--   * foreign keys to the collar and to the code lists
--   * an EXCLUDE constraint that forbids overlapping intervals of one hole
--     (lithology, assay, alteration and core-run tables)
-- Run: psql -f sql/postgis/schema.sql   (or PostgisLoader.create_schema())

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS geodb;
SET search_path TO geodb, public;

-- EPSG:9490 was added to the EPSG registry after many PostGIS builds were made: register it when
-- the build does not know it. The definition is the EPSG one (read from the PROJ database).
INSERT INTO public.spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text)
SELECT 9490, 'EPSG', 9490,
       'PROJCS["SRGI2013 / UTM zone 50S",GEOGCS["SRGI2013",DATUM["Sistem_Referensi_Geospasial_Indonesia_2013",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","1293"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","9470"]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",117],PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],PARAMETER["false_northing",10000000],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],AUTHORITY["EPSG","9490"]]',
       '+proj=utm +zone=50 +south +ellps=WGS84 +units=m +no_defs'
WHERE NOT EXISTS (SELECT 1 FROM public.spatial_ref_sys WHERE srid = 9490);

-- Code lists (loaded from src/porphyry_geomodel/standards/*.csv) ------------------------------
CREATE TABLE IF NOT EXISTS std_lithology   (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_weathering  (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_alteration  (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_sample_type (code text PRIMARY KEY, description text NOT NULL);
CREATE TABLE IF NOT EXISTS std_hole_type   (code text PRIMARY KEY, description text NOT NULL);

-- Drillholes -----------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dh_collar_pt (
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
    survey_confidence text NOT NULL,
    survey_method text,
    easting       numeric(12, 3),
    northing      numeric(12, 3),
    ellipsoidal_height_m numeric(9, 3),
    geoid_n_m     numeric(7, 3),
    epoch         numeric(9, 4),
    accuracy_m    numeric(6, 3),
    accuracy_v_m  numeric(6, 3),
    geom          geometry(Point, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_trace_ln3d (
    hole_id       text PRIMARY KEY REFERENCES dh_collar_pt (hole_id),
    max_depth_m   numeric(8, 2) NOT NULL CHECK (max_depth_m > 0),
    n_assays      integer NOT NULL CHECK (n_assays >= 0),
    geom          geometry(LineStringZ, 9490) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_survey_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
    depth_m       numeric(8, 2) NOT NULL CHECK (depth_m >= 0),
    azimuth_deg   numeric(6, 2) NOT NULL CHECK (azimuth_deg >= 0 AND azimuth_deg < 360),
    dip_deg       numeric(6, 2) NOT NULL CHECK (dip_deg BETWEEN -90 AND 90),
    source        text NOT NULL,
    instrument    text,
    north_ref     text,
    azimuth_raw_deg numeric(6, 2),
    survey_date   date,
    declination_deg numeric(6, 3),
    mag_field_nt  numeric(7, 0),
    mag_dip_deg   numeric(6, 2),
    PRIMARY KEY (hole_id, depth_m)
);

CREATE TABLE IF NOT EXISTS dh_lithology_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    lith_code     text NOT NULL REFERENCES std_lithology (code),
    weathering    text NOT NULL REFERENCES std_weathering (code),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_lithology_interval CHECK (from_m < to_m),
    CONSTRAINT ex_lithology_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_assay_tbl (
    sample_id     text PRIMARY KEY,
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    cu_pct        numeric(10, 5),
    au_ppm        numeric(10, 5),
    cu_flag       text NOT NULL,
    au_flag       text NOT NULL,
    batch_id      text,
    lab_method    text,
    certificate_no text,
    received_on   date,
    reported_on   date,
    sample_status text NOT NULL,
    qc_status     text NOT NULL,
    CONSTRAINT ck_assay_interval CHECK (from_m < to_m),
    CONSTRAINT ex_assay_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_alteration_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    alt_code      text NOT NULL REFERENCES std_alteration (code),
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_alteration_interval CHECK (from_m < to_m),
    CONSTRAINT ex_alteration_no_overlap
        EXCLUDE USING gist (hole_id WITH =, numrange(from_m, to_m, '[)') WITH &&)
);

CREATE TABLE IF NOT EXISTS dh_recovery_tbl (
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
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
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
    from_m        numeric(8, 2) NOT NULL,
    to_m          numeric(8, 2) NOT NULL,
    density_t_m3  numeric(6, 3) NOT NULL CHECK (density_t_m3 > 0),
    method        text NOT NULL,
    PRIMARY KEY (hole_id, from_m),
    CONSTRAINT ck_density_interval CHECK (from_m < to_m)
);

CREATE TABLE IF NOT EXISTS dh_seqcu_tbl (
    sample_id     text PRIMARY KEY REFERENCES dh_assay_tbl (sample_id),
    cu_t_pct      numeric(10, 5) NOT NULL,
    cu_as_pct     numeric(10, 5) NOT NULL,
    cu_cn_pct     numeric(10, 5) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_multielement_tbl (
    sample_id     text PRIMARY KEY REFERENCES dh_assay_tbl (sample_id),
    mo_ppm        numeric(10, 3) NOT NULL,
    s_pct         numeric(10, 4) NOT NULL
);

CREATE TABLE IF NOT EXISTS dh_composite_pt3d (
    hole_id       text NOT NULL REFERENCES dh_collar_pt (hole_id),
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
    hole_id              text PRIMARY KEY REFERENCES dh_collar_pt (hole_id),
    easting_legacy       numeric(12, 2) NOT NULL,
    northing_legacy      numeric(12, 2) NOT NULL,
    datum_shift_m        numeric(8, 2)  NOT NULL,
    operation            text NOT NULL,
    operation_accuracy_m numeric(6, 2)  NOT NULL,
    geom                 geometry(Point, 9490) NOT NULL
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

-- Spatial indexes ------------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_dh_collar_geom      ON dh_collar_pt      USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_dh_trace_geom       ON dh_trace_ln3d     USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_dh_composite_geom   ON dh_composite_pt3d USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geochem_soil_geom   ON geochem_soil_pt   USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geochem_rock_geom   ON geochem_rockchip_pt USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_geophys_mag_geom    ON geophys_mag_pt    USING gist (geom);
