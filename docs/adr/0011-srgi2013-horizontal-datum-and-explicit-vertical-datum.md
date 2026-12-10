# ADR-0011: SRGI2013 as the horizontal datum and an explicit vertical datum

Status: Accepted (2026-12-10) · Supersedes the CRS choice in ADR-0004 (WGS 84 / UTM 50S, EPSG:32750)

## Context

ADR-0004 chose WGS 84 / UTM 50S (EPSG:32750) for every layer. An Indonesian deliverable is
expected on the national datum, SRGI2013, which is a dynamic datum (frame epoch 2012.0) that
differs from WGS 84 by decimetres at the site and moves with the plate. Heights were also
undefined: "elevation" could be ellipsoidal (GNSS) or orthometric, and the two differ by
about 48 m in Kalimantan.

## Decision

- **Horizontal:** deliverables use SRGI2013 / UTM zone 50S, **EPSG:9490** (geographic 2D 9470,
  3D 9469, geocentric 9468). The codes are read from the PROJ database, not copied from
  memory. WGS 84 (EPSG:4326) stays only for the regional `ref_` layer and web GeoJSON.
- **Epoch:** PROJ applies static operations. The difference to WGS 84 (0.18 m at the site) and
  the plate-motion effect at the survey epoch (about 0.45 m since 2012.0, rate to verify) are
  reported in `geodesy_report.md`; they are not applied. Adjustment to JKHN control is out of
  scope and says so.
- **Vertical:** elevation is **orthometric height H** above EGM2008 (EPSG:3855) through PROJ
  with the grid `us_nga_egm08_25.tif` from `cdn.proj.org`; a 96 x 96 cell crop around the site is
  committed (public domain, source and checksum in `data/reference/SOURCES.md`) so tests and
  CI never need the network. `h = H + N`; N = +47.67 m at the site. RL = elevation + 1000 m is
  defined relative to that datum.
- **Never silent:** a position outside the grid crop, or a geoid whose grid is not distributed
  (InaGeoid2020), raises `GeoidGridMissingError`; it is never read as N = 0.
- **National geoid:** InaGeoid2020 (BIG), version 2.0 as listed by `srgi.big.go.id`, is
  documented but not used: PROJ does not distribute its grids. EGM2008 stands in; the version
  must be verified with BIG before real work.
- **3D layers** carry the vertical datum in `meta_layer.vertical_datum`; the standards rule
  `STD-VDATUM` rejects a layer with Z and no datum. EPSG:9490 + EPSG:3855 is an ad-hoc
  compound CRS, not an EPSG-registered one.
- **Legacy datums** (ID74, Gunung Segara, DGN95, DGN95 / TM-3) are looked up in PROJ with their
  EPSG codes, operation and stated accuracy (`docs/geodesy.md`). The operation is chosen by area
  of use first, then by stated accuracy; ballpark transformations are refused.

## Consequences

Layers, the PostGIS schema (SRID 9490), the QGIS project and the maps use EPSG:9490. The old
EPSG:32750 is rejected by `STD-CRS-ALLOWED`. The committed geoid crop adds about 32 kB. The
accuracy of heights is that of EGM2008 (0.11 m stated), not of a national model.
