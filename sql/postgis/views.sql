-- Views (applied after functions.sql by PostgisLoader). Tests: tests/integration/gis/
-- test_postgis_spatial.py. No percent sign in this file (see audit.sql).
SET search_path TO geodb, public;

-- Permit overlap with each overlay, in hectares ----------------------------------------------
-- Planar intersection on the project UTM grid (EPSG:9490), then the area of the intersection on
-- the WGS 84 ellipsoid: transform to longitude and latitude, cast to geography, ST_Area, /1e4. This
-- is what the pipeline does (ShapelyOverlayMeasure: shapely intersection, geodesic area).
-- geography needs longitude and latitude, so a bare ST_Intersection(...)::geography on SRID 9490
-- would be an error; the ST_Transform is not optional.
CREATE OR REPLACE VIEW geodb.v_permit_overlap_zone AS
SELECT z.category, z.zone_id, z.class_code, z.status,
       ST_Area(ST_Transform(
           ST_CollectionExtract(ST_Intersection(z.geom, p.geom), 3), 4326)::geography) / 1e4
           AS overlap_ha
FROM (
    SELECT 'forest_area' AS category, zone_id, code AS class_code, ppkh_status AS status, geom
    FROM geodb.land_forest_pl
    UNION ALL
    SELECT 'spatial_plan', zone_id, code, '', geom FROM geodb.land_spatialplan_pl
    UNION ALL
    SELECT 'neighbour_permit', zone_id, code, '', geom FROM geodb.land_neighbourpermit_pl
    UNION ALL
    SELECT 'land_parcel', zone_id, code, '', geom FROM geodb.land_parcel_pl
) AS z
CROSS JOIN geodb.permit_boundary_pl AS p;

-- The same per class (and PPKH status), plus the part of the permit outside every forest zone
-- (class APL) and outside every plan zone (class NONE), as the pipeline tabulates them.
CREATE OR REPLACE VIEW geodb.v_permit_overlap_class AS
SELECT category, class_code, status, sum(overlap_ha) AS overlap_ha
FROM geodb.v_permit_overlap_zone
GROUP BY category, class_code, status
UNION ALL
SELECT 'forest_area', 'APL', '',
       ST_Area(ST_Transform(ST_CollectionExtract(
           ST_Difference(p.geom, (SELECT ST_Union(geom) FROM geodb.land_forest_pl)), 3), 4326)::geography) / 1e4
FROM geodb.permit_boundary_pl AS p
UNION ALL
SELECT 'spatial_plan', 'NONE', '',
       ST_Area(ST_Transform(ST_CollectionExtract(
           ST_Difference(p.geom, (SELECT ST_Union(geom) FROM geodb.land_spatialplan_pl)), 3), 4326)::geography) / 1e4
FROM geodb.permit_boundary_pl AS p;

-- Pit-shell overlap with each constraint layer, in hectares (spec 005 AC86, ADR-0027) -------------
-- One row per shell and constraint, applied or not: the part of the footprint outside the permit,
-- and the part inside the protection forest (status OPEN_PIT_PROHIBITED), the river buffer
-- (spatial-plan code PROT) and the neighbouring permit. Measured as v_permit_overlap_zone is:
-- planar difference or intersection on EPSG:9490, geodesic area on the WGS 84 ellipsoid. A layer
-- with no zone measures 0. The constrained shell should measure 0 against every layer.
CREATE OR REPLACE VIEW geodb.v_pit_shell_overlap AS
SELECT s.shell_id, c.constraint_key,
       COALESCE(ST_Area(ST_Transform(ST_CollectionExtract(
           CASE WHEN c.mode = 'outside' THEN ST_Difference(s.geom, c.geom)
                ELSE ST_Intersection(s.geom, c.geom) END, 3), 4326)::geography) / 1e4, 0)
           AS overlap_ha
FROM geodb.bm_pit_shell_pl AS s
CROSS JOIN (
    SELECT 'permit' AS constraint_key, 'outside' AS mode, ST_Union(geom) AS geom
    FROM geodb.permit_boundary_pl
    UNION ALL
    SELECT 'protection_forest', 'inside', ST_Union(geom)
    FROM geodb.land_forest_pl WHERE ppkh_status = 'OPEN_PIT_PROHIBITED'
    UNION ALL
    SELECT 'river_buffer', 'inside', ST_Union(geom)
    FROM geodb.land_spatialplan_pl WHERE code = 'PROT'
    UNION ALL
    SELECT 'neighbour_permit', 'inside', ST_Union(geom) FROM geodb.land_neighbourpermit_pl
) AS c;

-- Collars outside the permit ---------------------------------------------------------------------
-- The collar position (Z dropped) is tested against the permit polygon with ST_Covers, so a collar
-- exactly on the boundary counts as inside, as in the pipeline (ShapelyPermitContainment).
CREATE OR REPLACE VIEW geodb.v_collar_outside_permit AS
SELECT c.hole_id, c.hole_type, p.permit_id,
       ST_Distance(ST_Force2D(c.geom), p.geom) AS distance_to_permit_m
FROM geodb.dh_collar_pt3d AS c
CROSS JOIN geodb.permit_boundary_pl AS p
WHERE NOT ST_Covers(p.geom, ST_Force2D(c.geom));

-- QC failures by batch with the limits of configs/default.yaml -------------------------------------
CREATE OR REPLACE VIEW geodb.v_qc_failures_by_batch AS
SELECT * FROM geodb.qc_failures_by_batch();
