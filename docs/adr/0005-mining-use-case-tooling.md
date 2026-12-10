# ADR-0005: Tooling for the mining GIS use cases

Status: Accepted (2026-12-10) · Adds to ADR-0001 and ADR-0004

## Context

Spec 002 adds geoscience database, standards, datums, targeting, interoperability with 3D
modelling packages, permit layouts, field collection, web delivery and training.

## Decision

Add only these dependencies, all permissively licensed and pip-installable:

- `ezdxf` (MIT): DXF read/write for 3D polylines and 3DFACE meshes, the exchange format every
  mining package imports.
- `omf` (MIT, Open Mining Format by the Global Mining Guidelines Group): vendor-neutral 3D
  exchange read by Leapfrog and others. Optional: if it does not install on Python 3.12, supersede
  this point and keep DXF, TSurf and Surpac exports.
- `rasterio` (BSD-3): GeoTIFF for magnetic and prospectivity grids.
- `matplotlib-scalebar` (BSD): scale bars on cartographic figures.
- `jinja2` (BSD-3): HTML technical report and Pages site.
- `sqlalchemy` and `psycopg[binary]` (MIT / LGPL client library, not linked into code
  distribution): optional extra `postgis` for the PostGIS adapter.
- `nbclient` and `ipykernel` (BSD): execute training notebooks in tests.

Used but not dependencies: QGIS 4 (desktop, `.qml` styles and `.qpt` layout templates), QField
(mobile field app), MapLibre GL JS (BSD-3, loaded in the Pages site), PostGIS docker image.

GOCAD TSurf and Surpac string/DTM are small documented text formats: the project writes and reads
them itself, with round-trip tests, rather than adding a dependency.

## Consequences

Interoperability is demonstrated with formats the target software imports, without licences.
Each optional piece degrades to a documented skip instead of breaking the pipeline.
