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

-- Pit-shell overlap with each constraint layer, in hectares (spec 005 AC86) -----------------------
-- One row per shell and constraint layer; see geodb.pit_shell_overlap in functions.sql.
CREATE OR REPLACE VIEW geodb.v_pit_shell_overlap AS
SELECT * FROM geodb.pit_shell_overlap();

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

-- Best value per sample and element (ADR-0033) -----------------------------------------------------
-- The priority rule of domain.assay_store.best_values, stated in SQL. Only original and re-assay
-- rows are candidates: an umpire or duplicate result is a check and is never chosen. A usable
-- result has a value and the flag ok or below_detection. Rank 1 is an accepted (usable) re-assay,
-- 2 a usable original, 3 an original that is not usable (the sample then keeps that result's flag
-- and has no value), 4 a re-assay that is not usable and has no original to fall back on. Among
-- re-assays the latest reported one wins (result_id breaks a tie); the C collation makes the tie
-- break the same as the byte order that Python uses for the same text.
CREATE OR REPLACE VIEW geodb.v_best_value AS
SELECT sample_id, element,
       CASE WHEN usable THEN value END AS value,
       value_flag AS flag,
       result_id,
       result_type,
       CASE rnk WHEN 1 THEN 'accepted_reassay' WHEN 2 THEN 'original' ELSE 'no_usable_result' END AS rule
FROM (
    SELECT r.*,
           (r.value IS NOT NULL AND r.value_flag IN ('ok', 'below_detection')) AS usable,
           row_number() OVER (
               PARTITION BY r.sample_id, r.element
               ORDER BY k.rnk,
                        CASE WHEN k.rnk = 1 THEN r.reported_on END DESC NULLS LAST,
                        CASE WHEN k.rnk = 1 THEN r.result_id END COLLATE "C" DESC,
                        r.result_id COLLATE "C"
           ) AS pick,
           k.rnk
    FROM geodb.dh_result_tbl AS r
    CROSS JOIN LATERAL (
        SELECT CASE
                   WHEN r.value IS NOT NULL AND r.value_flag IN ('ok', 'below_detection')
                        AND r.result_type = 'reassay' THEN 1
                   WHEN r.value IS NOT NULL AND r.value_flag IN ('ok', 'below_detection')
                        AND r.result_type = 'original' THEN 2
                   WHEN r.result_type = 'original' THEN 3
                   ELSE 4
               END AS rnk
    ) AS k
    WHERE r.result_type IN ('original', 'reassay')
) AS ranked
WHERE pick = 1;

-- The wide form: one row per sample with the best Cu and Au, where each came from, and the batch
-- of the original analysis (the flat assay table of the GeoPackage, dh_assay_tbl, in one view).
CREATE OR REPLACE VIEW geodb.v_assay AS
SELECT s.sample_id, s.hole_id, s.from_m, s.to_m, s.sample_status,
       cu.value AS cu_pct, au.value AS au_ppm,
       cu.flag AS cu_flag, au.flag AS au_flag,
       cu.result_id AS cu_result_id, au.result_id AS au_result_id,
       CASE WHEN cu.result_type = 'reassay' THEN 'reassay' ELSE 'original' END AS cu_source,
       CASE WHEN au.result_type = 'reassay' THEN 'reassay' ELSE 'original' END AS au_source,
       o.batch_id, o.method AS lab_method, o.certificate_no, o.received_on, o.reported_on, o.qc_status
FROM geodb.dh_sample_tbl AS s
LEFT JOIN geodb.v_best_value AS cu ON cu.sample_id = s.sample_id AND cu.element = 'cu'
LEFT JOIN geodb.v_best_value AS au ON au.sample_id = s.sample_id AND au.element = 'au'
LEFT JOIN geodb.dh_result_tbl AS o
       ON o.sample_id = s.sample_id AND o.element = 'cu' AND o.result_type = 'original';
