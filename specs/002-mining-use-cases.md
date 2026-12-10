# Spec 002 — Mining GIS use cases mapped to a GIS Senior Engineer role

Status: Accepted (2026-12-10) · Extends spec 001 (its AC1–AC15 still apply) · Owner: Romi Julianto

## 1. Why

Spec 001 covers drillholes to resource. A GIS Senior Engineer in mineral exploration is also
judged on the geoscience database, data standards, datums, exploration targeting, exchange with
3D modelling packages (Leapfrog, Micromine, Datamine, Surpac), permit and report maps, field data
collection, web delivery and training. Each use case below is common practice in mining and maps
to one or more role requirements. All data stay synthetic and the location fictional (ADR-0003).

## 2. Use cases

| UC | Use case | Role requirement covered | Open-source tools |
|---|---|---|---|
| UC-1 | **Central geoscience database**: drillholes plus synthetic surface geochemistry (soil and rock-chip, multi-element Cu-Au-Mo core with As-Pb-Zn distal halo, leaching effects) and a ground magnetic survey (high over the magnetite-bearing potassic core, low over the phyllic halo), in one schema | Manage centralised geological, geochemical and geophysical databases; PostgreSQL/PostGIS and SQL | PostGIS (docker), GeoPackage, SQLAlchemy + psycopg, rasterio |
| UC-2 | **Data standards as code**: naming convention for files and layers, code libraries (lithology, alteration, weathering, sample type, QC type), required fields and metadata; `pgm standards check` validates a GeoPackage against them | GIS data standards, naming conventions, workflows, documentation | pydantic, YAML/CSV code lists |
| UC-3 | **CRS and datums**: local mine grid ↔ WGS 84 / UTM 50S ↔ WGS 84, plus legacy collars in an older Indonesian datum (ID74 or DGN95) transformed to WGS 84 with the pyproj operation and its stated accuracy reported | CRS, projections, datums | pyproj (PROJ) |
| UC-4 | **Exploration targeting**: knowledge-driven prospectivity (geochemical index, magnetic response, distance to intrusive contact and structures) combined by fuzzy overlay; ranked drill targets with rationale; validated against the synthetic true footprint (ROC AUC) | Spatial analysis for exploration target identification | numpy, scipy, rasterio, geopandas, scikit-learn metrics only if already present, else own AUC |
| UC-5 | **GIS ↔ 3D modelling interoperability**: export drillhole CSV sets ready for Leapfrog/Micromine/Datamine import, Open Mining Format (OMF), DXF (3D polylines, 3DFACE meshes), GOCAD TSurf, Surpac string/DTM, block model CSV; import a surface back into GIS as footprint and contours | GIS interoperability and integration with 3D geological modelling software (stated as critical) | omf, ezdxf, own TSurf/Surpac writers and readers |
| UC-6 | **Permit and technical map layouts**: fictional IUP-style permit polygon with vertex table in DMS (WGS 84) and UTM, geodesic area in hectares; A3 layouts with title block, inset, graticule, scale bar, north arrow, legend, CRS note and disclaimer; a QGIS print layout template for desktop editing | Maps and layouts for technical reports and regulatory submissions; digital cartography | matplotlib + matplotlib-scalebar, pyproj Geod, QGIS 4 (.qpt template) |
| UC-7 | **Field data collection**: field-mapping GeoPackage template (outcrop observations, rock-chip and soil samples) with value lists and constraints, QField packaging guide, and validated import back into the database | Technical support for site teams; mobile data collection tools | GeoPackage constraints, QField (mobile, external app), QGIS |
| UC-8 | **Technical report and web delivery**: generated HTML technical report, a web map (collars, permit, geochemistry, targets, sections) and the 3D viewer on GitHub Pages | Geospatial reports, documentation, 3D visualisation, communication with non-specialists | MapLibre GL JS, PyVista/vtk.js export, Jinja2 |
| UC-9 | **Training module**: a workshop (notebooks with exercises and solutions) from drillhole validation to the 3D model, executed in CI | Training for site teams | Jupyter notebooks, nbclient |

## 3. Acceptance criteria

| ID | Criterion (checkable) |
|---|---|
| AC16 | UC-1: one schema (GeoPackage, and PostGIS DDL with check, foreign-key and exclusion constraints) holds drillholes, soil, rock-chip and magnetic data; loaders tested; with docker available, a test loads PostGIS and a constraint violation is rejected (skipped, not failed, when docker is absent) |
| AC17 | UC-2: `pgm standards check` passes on the produced GeoPackage and reports each violation type on a deliberately broken copy (test per rule); `docs/data-standards.md` documents the convention and code lists |
| AC18 | UC-3: mine-grid round trip under 1 mm; legacy-datum collars transformed with a named pyproj operation whose accuracy is reported; every exported layer declares EPSG |
| AC19 | UC-4: prospectivity raster (GeoTIFF) and a ranked target table; ROC AUC against the synthetic true mineralised footprint at least 0.80; method and weights documented |
| AC20 | UC-5: every export format is written and read back with geometry equal within 1e-6 m (DXF via ezdxf, OMF via omf if it installs on Python 3.12, else recorded as a superseding ADR and skipped); drillhole CSV headers documented per package; a surface imported back yields a footprint polygon and contours in the GeoPackage |
| AC21 | UC-6: permit map and two technical layouts exported as PDF and PNG at A3; vertex table in DMS and UTM; geodesic area reported next to planar UTM area; QGIS `.qpt` template committed |
| AC22 | UC-7: field template GeoPackage with value lists and constraints; importing a sample field dataset flags invalid records; QField guide in `docs/field-data.md` |
| AC23 | UC-8: GitHub Pages site with landing page, web map, 3D viewer and HTML technical report, all labelled synthetic |
| AC24 | UC-9: at least two training notebooks with exercises and solutions run without error in CI |

## 4. Delivery

Phase 2 (geomodel) adds UC-5. A parallel Phase 4a adds UC-1, UC-2, UC-3, UC-4, UC-6, UC-7. Phase 3
(estimation) follows Phase 2. Phase 5 delivers UC-8, UC-9, the README for HR and geologists, and
publication on GitHub.
