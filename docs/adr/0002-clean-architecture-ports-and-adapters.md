# ADR-0002: Clean architecture with ports and adapters

Status: Accepted (2026-12-10)

## Context

Geomodelling code usually lives in notebooks where data access, maths and plotting are mixed,
which is hard to test or extend. The project is also a public showcase of engineering practice
(clean architecture, SOLID, DRY, OOP) for geologists and engineers.

## Decision

Four layers under `src/porphyry_geomodel/`: `domain` (entities, value objects, pure rules and
maths; standard library and numpy only), `application` (one use-case class per step, ports as
`typing.Protocol`), `infrastructure` (adapters for GemPy, gstools, PyVista, GeoPackage, PostGIS,
pyproj, matplotlib, downloads, the synthetic generator) and `interfaces` (Typer CLI and the
composition root). Dependencies point inward only, enforced by an `import-linter` layers
contract in CI. Validation and QA/QC checks are strategy objects behind one protocol.
Configuration is a validated pydantic model loaded from YAML; no module reads global state.

## Consequences

More files than a notebook, and adapters need thin wrappers around library APIs. In return each
step is unit-testable with fakes, engines are swappable, and the dependency rule is checked by a
machine rather than by review. A narrative notebook still exists, but it only calls use cases.
