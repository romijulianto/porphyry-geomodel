# ADR-0004: Storage, coordinate systems and toolchain

Status: Accepted (2026-12-10)

## Decision

- **Storage:** GeoPackage is the default store and exchange format (single file, QGIS-native,
  no server, works in CI). PostGIS is an optional adapter with `docker/compose.postgis.yml` and a
  schema that enforces interval integrity (check, foreign key and exclusion constraints).
- **CRS chain:** local mine grid ↔ WGS 84 / UTM 50S (EPSG:32750) ↔ WGS 84 (EPSG:4326) via a
  documented similarity transform and pyproj; every exported layer declares its EPSG code; the
  location is fictional.
- **Toolchain:** Python 3.12 managed by `uv` (`uv.lock` committed), src layout, Typer CLI,
  pydantic settings, pytest (+ hypothesis for interval rules, pytest-cov), ruff (lint + format),
  mypy strict on `domain` and `application`, import-linter, pre-commit, GitHub Actions CI and
  Pages. Code MIT-licensed; synthetic data CC BY 4.0; public data keeps its own license.
- **Commit hygiene:** repo-local author `Romi Julianto <romyjulians@gmail.com>`;
  `.githooks/commit-msg` rejects AI-attribution trailers; Conventional Commits.

## Consequences

The pipeline runs anywhere without a database; PostGIS demonstrates enterprise data integrity
for readers who want it, and CI can exercise it with a `postgis/postgis` service container.
