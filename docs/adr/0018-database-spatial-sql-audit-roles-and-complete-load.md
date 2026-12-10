# ADR-0018: PostGIS as a governed database: spatial SQL, a complete load, roles, audit and tighter schema

Status: Accepted (2026-12-11) · Spec 004 AC57 to AC60 · Refines the PostGIS adapter of ADR-0005

## Context

The first review found the PostGIS side thin: it loaded part of the GeoPackage layers, had no
spatial views, no role separation and no audit trail, collars were flat points, status columns
were free text and density intervals could overlap. The live tests ran only in CI, so every change
below is checked there and not on the author's laptop (no container runtime; TD-013).

## Decision

1. **Spatial SQL in the database, checked against Python.** `sql/postgis/views.sql` and
   `functions.sql` are applied after `schema.sql`:
   - `v_permit_overlap_zone` and `v_permit_overlap_class`: overlap of the permit with each overlay
     in hectares. The intersection is planar in UTM 50S; the area is geodesic
     (`ST_Area(ST_Transform(geom, 4326)::geography) / 1e4`, so the WGS 84 ellipsoid). The
     `::geography` cast needs a geographic SRID; casting the projected geometry would fail.
   - `v_collar_outside_permit`.
   - `composites_near_stock(max_distance_m, stock_surface)`: 3D distance of each composite to the
     modelled stock.
   - `qc_failures_by_batch(...)` and `v_qc_failures_by_batch`: the CRM, blank and mislabel logic of
     the pipeline in SQL, with the thresholds as arguments.
   Each has a live test against the Python result: overlap 0.01 ha, 3D distance 1e-3 m, collars and
   QC failures as exact sets and counts.
2. **The stock is represented by its TIN, not a footprint polygon.** The model writes
   `geol_stock_tin_pl3d`: the triangulated top surface as PolygonZ faces (surface, triangle_no,
   area_m2). A footprint polygon would give a 2D distance and cannot say how far a composite is
   above or below the dome; a precomputed attribute would go stale when the model is rebuilt. The
   TIN is the same surface the pipeline uses. `ST_3DDistance` supports polygons in 3D and
   `ST_3DDWithin` adds a bounding-box test that uses a `gist_geometry_ops_nd` index
   (https://postgis.net/docs/ST_3DDistance.html, https://postgis.net/docs/ST_3DDWithin.html). The
   distance is unsigned (TD-019).
3. **A complete, strict load.** `infrastructure/postgis_layers.py` holds `LOAD_ORDER` and
   `SKIPPED_LAYERS`, the latter with a reason per layer (derived web, reprojected or export-only
   copies). The loader raises `UnknownLayerError` for a layer in neither list, so a new layer must
   be classified in the same commit. A unit test checks the behaviour without a database; an
   integration test checks that every layer of the published GeoPackage is classified. New tables:
   `dh_crm_tbl`, `dh_qc_tbl`, `dh_query_tbl` (the curation register of ADR-0015), `dh_extract_tbl`
   and `dh_extract_table_tbl` (extract versions with the manifest hashes). The project layer set
   has 39 layers: 28 loaded, 11 skipped.
4. **Roles and audit.** `roles.sql` creates `geodb_reader` (SELECT only) and `geodb_editor` (DML on
   the data tables, no write access to the `std_*` code tables), both `NOLOGIN`: a deployment
   grants them to real login roles. No password is in any tracked file; the CI password remains the
   throwaway of the service container. `audit.sql` adds `created_at`, `created_by`, `updated_at`,
   `updated_by` to every table with one trigger function (`geodb.audit_stamp`, using
   `current_user`), so the stamp cannot be skipped by a client. Live tests: the reader cannot
   insert (`SET ROLE`), an update changes `updated_at` and `updated_by`.
   Role syntax: https://www.postgresql.org/docs/16/sql-createrole.html.
5. **Tighter schema.**
   - Collars are `Point Z` and the layer is renamed `dh_collar_pt3d` (STD-GEOM requires `3d` for Z
     layers). `ck_collar_z` ties `ST_Z(geom)` to `elevation_m` within 1 cm. Workstreams that
     reference `dh_collar_pt` must follow the rename.
   - Eleven `std_*` code tables are generated from the packaged standards, so the vocabulary has one
     source. Status, flag, `source` and `method` columns carry CHECK constraints.
   - Assays carry `cu_dl_pct`, `au_dl_ppm`, `cu_unit`, `au_unit` and `laboratory`. Detection limits
     come from the QA/QC configuration; units are the assumed `pct` and `ppm` (the generator writes
     one unit per element); the laboratory is derived from the certificate number. These are stated
     in the data dictionary.
   - Density intervals use an EXCLUDE constraint (`btree_gist`), like assays, lithology, alteration
     and recovery: five in all. The constraint-parity test translates each CHECK expression to a
     Python predicate and runs the GeoPackage rows through it, so the two sides cannot drift.
6. **EPSG:9490 states its datum step.** The `spatial_ref_sys` row (inserted only when the PostGIS
   build lacks it) carries `+towgs84=0,0,0,0,0,0,0` and `TOWGS84[0,0,0,0,0,0,0]`, because PostGIS
   reads the proj4 text and a missing step is a silent assumption. Decision: SRGI2013 is treated as
   WGS 84-equivalent at the metre level, as the pipeline does. pyproj with PROJ 9.8.1 routes
   9490 to 4326 through another datum (about 0.18 to 0.2 m); the areas of AC57 are insensitive
   to it and the live test of the transform allows 0.5 m. The wording of the geodesy notes is the
   topic of workstream E.
7. **No percent sign in the SQL files.** psycopg3 reads `%` as a placeholder in `exec_driver_sql`;
   a test enforces it.

## Consequences

- Spatial answers can be had in SQL and are proved equal to the pipeline, within stated tolerances.
- A new GeoPackage layer fails the load until classified; that is intended.
- Other workstreams adding columns to collars or surveys must add them to `schema.sql`, the layer
  builders, `LOAD_ORDER`/standards CSVs and the parity test in one change.
- Everything here runs live only in the `postgis` CI job (TD-013).
