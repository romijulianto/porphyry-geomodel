-- Spatial and QA/QC functions (applied after audit.sql by PostgisLoader). Each has a test in
-- tests/integration/gis/test_postgis_spatial.py that compares it with the result of the Python
-- pipeline on the same data. No percent sign in this file (see audit.sql).
SET search_path TO geodb, public;

-- Composites within a 3D distance of the modelled stock ---------------------------------------
-- The stock is the triangulated stock contact of the geological model (geol_stock_tin_pl3d, one
-- 3D triangle per row, Z = elevation, the same datum as the composites). Distance is the unsigned
-- 3D distance from the composite mid-point to the nearest triangle: it measures to the contact
-- surface, so a composite deep inside the stock is as far from the contact as one outside it by the
-- same amount; use it for "how close to the contact", not for "inside or outside".
-- Why a TIN and not a precomputed distance column: the answer then comes from the geometry in the
-- database, independent of the Python pipeline, so the two can be compared. ST_3DDWithin lets the
-- N-dimensional index (gist_geometry_ops_nd) prune triangles; ST_3DDistance is exact.
CREATE OR REPLACE FUNCTION geodb.composites_near_stock(
    max_distance_m double precision,
    stock_surface text DEFAULT NULL
) RETURNS TABLE (
    hole_id text,
    from_m numeric,
    to_m numeric,
    domain text,
    distance_m double precision
)
LANGUAGE sql STABLE AS $$
    SELECT c.hole_id, c.from_m, c.to_m, c.domain, d.distance_m
    FROM geodb.dh_composite_pt3d AS c
    CROSS JOIN LATERAL (
        SELECT min(ST_3DDistance(c.geom, t.geom)) AS distance_m
        FROM geodb.geol_stock_tin_pl3d AS t
        WHERE ST_3DDWithin(c.geom, t.geom, max_distance_m)
          AND (stock_surface IS NULL OR t.surface = stock_surface)
    ) AS d
    WHERE d.distance_m IS NOT NULL
$$;

-- Pit-shell overlap with each constraint layer, in hectares (spec 005 AC86, ADR-0027) ------------
-- One row per shell of bm_pit_shell_pl (or only the shell named) and constraint layer, applied or
-- not: the part of the footprint outside the permit, and the part inside the protection forest
-- (status OPEN_PIT_PROHIBITED), the river buffer (spatial-plan code PROT) and the neighbouring
-- permit. Measured as v_permit_overlap_zone is: planar difference or intersection on EPSG:9490,
-- geodesic area on the WGS 84 ellipsoid. A layer with no zone measures 0. The constrained shell
-- should measure 0 against every layer.
CREATE OR REPLACE FUNCTION geodb.pit_shell_overlap(
    only_shell text DEFAULT NULL
) RETURNS TABLE (
    shell_id text,
    constraint_key text,
    overlap_ha double precision
)
LANGUAGE sql STABLE AS $$
    SELECT s.shell_id, c.constraint_key,
           COALESCE(ST_Area(ST_Transform(ST_CollectionExtract(
               CASE WHEN c.mode = 'outside' THEN ST_Difference(s.geom, c.geom)
                    ELSE ST_Intersection(s.geom, c.geom) END, 3), 4326)::geography) / 1e4, 0)
    FROM geodb.bm_pit_shell_pl AS s
    CROSS JOIN (
        SELECT 'permit' AS constraint_key, 'outside' AS mode, ST_Union(p.geom) AS geom
        FROM geodb.permit_boundary_pl AS p
        UNION ALL
        SELECT 'protection_forest', 'inside', ST_Union(f.geom)
        FROM geodb.land_forest_pl AS f WHERE f.ppkh_status = 'OPEN_PIT_PROHIBITED'
        UNION ALL
        SELECT 'river_buffer', 'inside', ST_Union(z.geom)
        FROM geodb.land_spatialplan_pl AS z WHERE z.code = 'PROT'
        UNION ALL
        SELECT 'neighbour_permit', 'inside', ST_Union(n.geom)
        FROM geodb.land_neighbourpermit_pl AS n
    ) AS c
    WHERE only_shell IS NULL OR s.shell_id = only_shell
$$;

-- QC failures by batch --------------------------------------------------------------------------
-- The same rules as domain/qaqc_actions.py (one assessment for the review, the extract and this
-- function). A CRM insert is a mislabel when it is outside the failure limit of its labelled CRM in
-- some element and inside the failure limit of exactly one other CRM in both; mislabels are left
-- out. For each CRM and element the remaining inserts form a series ordered by batch and sample id
-- (byte order); a result beyond fail_sd is a failure, and a result beyond warn_sd (up to fail_sd)
-- that follows a result beyond warn_sd on the same side is a consecutive warning. A batch fails
-- when it has either. A blank above blank_multiplier times the detection limit is contaminated;
-- that does not fail the batch, it marks the neighbouring samples. Defaults are the limits of
-- configs/default.yaml (qaqc.limits), passed explicitly by the tests.
CREATE OR REPLACE FUNCTION geodb.qc_failures_by_batch(
    warn_sd double precision DEFAULT 2.0,
    fail_sd double precision DEFAULT 3.0,
    blank_multiplier double precision DEFAULT 5.0,
    cu_dl double precision DEFAULT 0.001,
    au_dl double precision DEFAULT 0.005
) RETURNS TABLE (
    batch_id text,
    n_crm_inserts bigint,
    n_crm_failures bigint,
    n_consecutive_warnings bigint,
    n_mislabels bigint,
    n_contaminated_blanks bigint,
    batch_failed boolean
)
LANGUAGE sql STABLE AS $$
    WITH crm_insert AS (
        SELECT q.sample_id, q.batch_id, q.crm_id, q.cu_pct, q.au_ppm
        FROM geodb.dh_qc_tbl AS q
        JOIN geodb.dh_crm_tbl AS c ON c.crm_id = q.crm_id
        WHERE q.qc_type = 'crm'
    ),
    mislabel AS (
        SELECT i.sample_id
        FROM crm_insert AS i
        JOIN geodb.dh_crm_tbl AS own ON own.crm_id = i.crm_id
        WHERE i.cu_pct IS NOT NULL AND i.au_ppm IS NOT NULL
          AND (abs((i.cu_pct - own.cu_cert) / own.cu_sd) > fail_sd
               OR abs((i.au_ppm - own.au_cert) / own.au_sd) > fail_sd)
          AND (SELECT count(*) FROM geodb.dh_crm_tbl AS o
               WHERE o.crm_id <> i.crm_id
                 AND abs((i.cu_pct - o.cu_cert) / o.cu_sd) <= fail_sd
                 AND abs((i.au_ppm - o.au_cert) / o.au_sd) <= fail_sd) = 1
    ),
    series AS (
        SELECT i.sample_id, i.batch_id, i.crm_id, e.element,
               (e.measured - e.cert) / e.sd AS z
        FROM crm_insert AS i
        JOIN geodb.dh_crm_tbl AS c ON c.crm_id = i.crm_id
        CROSS JOIN LATERAL (VALUES
            ('cu', i.cu_pct, c.cu_cert, c.cu_sd),
            ('au', i.au_ppm, c.au_cert, c.au_sd)
        ) AS e (element, measured, cert, sd)
        WHERE e.measured IS NOT NULL
          AND i.sample_id NOT IN (SELECT sample_id FROM mislabel)
    ),
    flagged AS (
        SELECT s.batch_id,
               abs(s.z) > fail_sd AS is_failure,
               (abs(s.z) <= fail_sd AND abs(s.z) > warn_sd
                AND lag(s.z) OVER w IS NOT NULL
                AND abs(lag(s.z) OVER w) > warn_sd
                AND sign(lag(s.z) OVER w) = sign(s.z)) AS is_consecutive
        FROM series AS s
        WINDOW w AS (PARTITION BY s.crm_id, s.element
                     ORDER BY s.batch_id COLLATE "C", s.sample_id COLLATE "C")
    ),
    per_batch AS (
        SELECT batch_id,
               count(*) FILTER (WHERE is_failure) AS n_failures,
               count(*) FILTER (WHERE is_consecutive) AS n_consecutive
        FROM flagged
        GROUP BY batch_id
    )
    SELECT b.batch_id,
           (SELECT count(*) FROM crm_insert AS i WHERE i.batch_id = b.batch_id),
           coalesce(p.n_failures, 0),
           coalesce(p.n_consecutive, 0),
           (SELECT count(*) FROM crm_insert AS i
            WHERE i.batch_id = b.batch_id AND i.sample_id IN (SELECT sample_id FROM mislabel)),
           (SELECT count(*) FROM geodb.dh_qc_tbl AS q
            WHERE q.batch_id = b.batch_id AND q.qc_type = 'blank'
              AND (q.cu_pct > blank_multiplier * cu_dl OR q.au_ppm > blank_multiplier * au_dl)),
           coalesce(p.n_failures, 0) + coalesce(p.n_consecutive, 0) > 0
    FROM (SELECT DISTINCT q.batch_id FROM geodb.dh_qc_tbl AS q) AS b
    LEFT JOIN per_batch AS p ON p.batch_id = b.batch_id
    ORDER BY b.batch_id COLLATE "C"
$$;
