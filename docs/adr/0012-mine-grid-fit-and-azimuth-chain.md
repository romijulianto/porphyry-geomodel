# ADR-0012: Mine grid by least-squares fit and an explicit azimuth chain

Status: Accepted (2026-12-10) · Refines the CRS chain of ADR-0004

## Context

The mine grid was defined by one point and a rotation, which cannot show whether the grid is
consistent with the survey control. A mine grid in practice is fitted to control points surveyed
in both systems, is ground-scaled, and azimuths of downhole surveys come from instruments that
north-seek in different ways.

## Decision

- **Fit:** the mine grid is a 2D Helmert (4-parameter) transformation estimated by least squares
  from at least three control points surveyed in both systems (`domain/helmert.py`). The
  default configuration lists five synthetic points with centimetre noise; the report gives the
  residuals, the RMS (7.7 mm), sigma0 and the degrees of freedom. The fitted transform is
  anchored at the deposit centre; the single-point definition survives only as the fitted
  result. Coordinates are centred before the solve (northings near 10^7 m).
- **Ground versus grid:** the mine grid is **ground-scaled**. The scale is the product of the UTM
  grid scale (PROJ `get_factors`) and the elevation factor R/(R + h): 1.0001766 at the site,
  +17.7 cm per km. The fit recovers it within 0.1 ppm, which is the check.
- **Azimuth chain:** `instrument -> true -> UTM grid -> mine grid`
  (`domain/azimuth.py`). `true = magnetic + declination` (east positive); `grid = true -
  convergence` with the convergence from pyproj; `mine = grid - rotation`. A gyro north-seeks and
  needs no declination.
- **Declination is a configured input** (`gis.azimuth`) with its model, date and source. The
  value used, +0.286 deg (WMM-2025, 2026-12-10), was read from the NOAA NCEI calculator API;
  the inclination (-26 deg) is illustrative and labelled so.
- **Magnetic tools** are unreliable in magnetite-rich porphyry (the rock distorts the field far
  more than the declination uncertainty): the documentation and the report state that a gyro
  survey is preferred.

## Consequences

Changing a control point or the declination changes the outputs through configuration, not code.
The residual table is synthetic and is not a field result. The fit needs a proper weighting and
outlier test before it is used on real control.
