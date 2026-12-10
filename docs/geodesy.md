# Geodesy and the CRS chain (Indonesian context)

All data in this repository are **synthetic and the location is fictional**. This page explains
the coordinate chain the pipeline uses and why. The numbers below are computed by
`uv run pgm crs` and written to `outputs/crs/geodesy_report.md` and `crs_report.md`; they are
the values of the default configuration at UTM 50S E 270000, N 9780000 (about 114.93 E, 1.99 S,
interior Central Kalimantan, fictional). Decisions: ADR-0011, ADR-0012 and ADR-0013.

## 1. Horizontal datum: SRGI2013

Deliverables are on **SRGI2013** (Sistem Referensi Geospasial Indonesia 2013, the national
geodetic datum of BIG), not on WGS 84. EPSG codes, read from the PROJ database at run time:

| Role | EPSG |
|---|---|
| Geographic 2D | 9470 |
| Geographic 3D | 9469 |
| Geocentric | 9468 |
| Projected, UTM zone 50S (deliverables) | **9490** |
| Compound with INAGeoid2020 v2 height (national) | 20043 |

SRGI2013 is a dynamic datum with a frame reference epoch of 2012.0. Two numbers matter at the
site:

- **Static difference.** The EPSG operation between WGS 84 and SRGI2013 (stated accuracy 1.2 m)
  moves the site by 0.18 m (dE +0.182 m, dN +0.024 m). A deliverable labelled WGS 84 and one
  labelled SRGI2013 differ by that much, and a GIS that ignores the label places them 0.18 m
  apart.
- **Epoch.** PROJ applies the static operation and no epoch. A GNSS fix in WGS 84 at the
  survey epoch (2026.94) differs from SRGI2013 by the plate motion since 2012.0: about 3 cm/yr
  for Sundaland (order of magnitude; rate to verify against the BIG velocity model) times 14.9 yr
  is about 0.45 m, so the offset of a raw GNSS fix is about 0.63 m, three times the static
  figure. Real control points must be adjusted to the national network (JKHN) or transformed
  with the BIG model; this project does not do that and says so in the report.

## 2. Vertical datum

- Elevation in every layer is **orthometric height H** above the geoid. GNSS measures
  **ellipsoidal height h**. They differ by the geoid undulation N: `h = H + N`.
- The geoid is **EGM2008** (EPSG:3855) through PROJ, grid `us_nga_egm08_25.tif` from
  `cdn.proj.org`. The repository holds a 96 x 96 cell crop around the site
  (`data/reference/proj`, source, checksum and public-domain status in
  `data/reference/SOURCES.md`) so tests and CI never need the network.
- At the site **N = +47.667 m** (stated accuracy of the operation 0.113 m). The mean collar
  elevation H = 450.05 m is therefore h = 497.71 m; a GNSS height used as an elevation
  without subtracting N would be 47.7 m too high.
- **RL = elevation + 1000 m**, with elevation the orthometric height above EGM2008. RL has no
  physical meaning of its own; it only keeps levels positive. RL 1450.0 m means H = 450.0 m.
- 3D layers (`dh_trace_ln3d`, `dh_composite_pt3d`, ...) carry the vertical datum in the
  `vertical_datum` field of `meta_layer`; rule `STD-VDATUM` fails a layer with Z and no datum.
  The pair EPSG:9490 + EPSG:3855 is an ad-hoc compound CRS, not an EPSG-registered one.
- **InaGeoid2020** (BIG) is the Indonesian national geoid. `srgi.big.go.id` lists version 2.0 as
  current. EPSG registers v1 (9471) and v2 (20036, with the compound CRS 20043), but PROJ does not
  distribute the grids (`INAGEOID2020v*.gtx`; BIG supplies them on request), so asking PROJ for
  them raises an error (`GeoidGridMissingError`) instead of silently returning N = 0. Verify the
  version with BIG before real work. Real heights for a licence application would use it.

## 3. Ground versus grid: the combined scale factor

| Factor | Value | Effect per km (grid minus ground) |
|---|---|---|
| UTM grid scale k (PROJ `get_factors`) | 1.0002549 | +0.255 m |
| Elevation factor R / (R + h), R = 6356.8 km | 0.9999217 | -0.078 m |
| Combined | **1.0001766** | **+0.177 m** |

The mine grid is **ground-scaled**: distances measured on the ground are the mine-grid
distances, so mine to UTM multiplies by 1.0001766 (17.7 cm per km of ground distance). A
grid-scaled mine grid (scale 1) agrees with the UTM grid but disagrees with tape and
total-station distances by the same amount. The choice is recorded in ADR-0012.

## 4. The mine grid is fitted, not declared

The mine grid is a **2D Helmert (4-parameter) transformation** fitted by least squares to five
synthetic control points surveyed in both systems (centimetre survey noise). The fit recovers
rotation 27.0016 deg and scale 1.0001765 (the PROJ combined factor to 0.1 ppm) with
residual RMS 7.7 mm (sigma0 9.9 mm, 6 degrees of freedom); the table of residuals is in
`geodesy_report.md`. The single reference point survives only as the fitted result, anchored at
the deposit centre (mine 10000 / 20000 = UTM 270000.003 / 9780000.006). The control table is
synthetic: the residuals are the noise put in, not a field result.

## 5. Azimuth chain

```
instrument (magnetic or gyro)  ->  true  ->  UTM grid  ->  mine grid
    true = magnetic + declination        grid = true - convergence        mine = grid - rotation
```

| Item | Value | Source |
|---|---|---|
| Declination | +0.286 deg east (+/- 0.293, -0.0105 deg/yr), WMM-2025, 2026-12-10 | NOAA NCEI geomagnetic calculator API, queried for the site; verified |
| Grid convergence | +0.0718 deg | pyproj `meridian_convergence` (grid north lies east of true north) |
| Mine-grid rotation | 27.0016 deg | the Helmert fit |
| Inclination | about -26 deg | **illustrative** (dipole approximation); not read from a calculator |

Example: a magnetic reading of 315.000 deg is 315.286 true, 315.214 grid and 288.213 mine; a
gyro reading of 315.000 deg is 314.928 grid and 287.927 mine. In magnetite-rich porphyry the
rock itself distorts the field far more than the model declination or its uncertainty, so a
magnetic downhole tool or compass is unreliable there and a **gyro (true-north) survey is
preferred**. The declination is a configured input (`gis.azimuth`) with its date and source; it
changes with time and with the model, so re-read it at every survey.

## 6. Legacy datums at the site

Each operation is chosen from the PROJ candidates by area of use first, then by stated accuracy.
Where only a ballpark transformation exists the route goes through WGS 84 and the accuracies add
in quadrature. The shift is the error made by reading legacy numbers as SRGI2013.

| Datum | EPSG (geographic / projected) | Operation | Stated accuracy | Shift at the site |
|---|---|---|---|---|
| ID74 (kept as the worked example) | 4238 / 23890 | ID74 to DGN95 (1) + DGN95 to SRGI2013 (1) | 3.2 m | 29.0 m |
| Gunung Segara (EPSG name "Segara") | 4613 / 2933 | Segara to WGS 84 (2) + inverse DGN95 to WGS 84 (1) + DGN95 to SRGI2013 (1) | 5.1 m | 106.8 m |
| DGN95, UTM | 4755 / 23880 | DGN95 to SRGI2013 (1) (EPSG:9472) | 0.2 m | 0.18 m |
| DGN95, TM-3 zone 50.1 (BPN parcels) | 4755 / 23837 | DGN95 to SRGI2013 (1) (EPSG:9472) | 0.2 m | 0.18 m |

- Segara: the EPSG area of use is the east Kalimantan coastal belt, the synthetic site is in the
  interior, so the stated accuracy is an extrapolation.
- TM-3 is the grid of BPN cadastral parcels. Its central-meridian point scale is 0.9999; parcel
  areas and distances are on the TM-3 grid, not on the UTM grid of the permit. The overlay parcels
  are quoted in TM-3 and reprojected to SRGI2013 / UTM (`gis.overlays.parcel_epsg`).
- The legacy coordinates in the tests are synthetic, generated with the inverse of the same
  operation: they prove wiring and sign, not the accuracy.

## 7. Permit polygon (WIUP/IUP practice)

The fictional permit is rectilinear on SRGI2013: every side runs along a parallel or a meridian,
corners are listed clockwise from the south-west in degrees, minutes and seconds
(`gis.permit.vertices_dms`), and the area is **geodesic, in hectares** (484.10 ha; the UTM grid
gives 484.35 ha, +0.051 %). Edges are densified along the graticule so the map polygon follows
the parallels instead of cutting across them. The only regulation this project names is
PP 96/2021, confirmed at `peraturan.bpk.go.id` as the framework for mineral and coal mining;
the format of a real permit follows the current ESDM rules (verify).

## 8. Synthetic overlays

Forest-area status (including a borrow-use approval, PPKH-style, case), a spatial plan
(RTRW-style), a neighbouring permit and TM-3 land parcels are **synthetic**, labelled as such in
every layer title, and form the GeoPackage layers `land_forest_pl`, `land_spatialplan_pl`,
`land_neighbourpermit_pl`, `land_parcel_pl` and the table `permit_overlap_tbl`
(`outputs/permit/permit_overlaps.md`):

| Category | Class | Overlap (ha) | % of permit |
|---|---|---|---|
| forest_area | HPT, PPKH required and not held | 37.48 | 7.7 |
| forest_area | HP, PPKH held (synthetic case) | 27.37 | 5.7 |
| forest_area | HL, no mining | 25.15 | 5.2 |
| forest_area | APL, outside the forest area | 394.11 | 81.4 |
| spatial_plan | MIN / PROT / PLANT / not zoned | 211.01 / 22.24 / 109.29 / 141.55 | 43.6 / 4.6 / 22.6 / 29.2 |
| neighbour_permit | IUP_EXP | 13.81 | 2.9 |
| land_parcel | COMMUNITY / PLANTATION_LEASE | 10.17 / 13.14 | 2.1 / 2.7 |

Zones of one kind do not overlap, so the forest and plan rows each add up to the permit area
(484.10 ha). Intersections are computed with shapely on the UTM grid and measured on the
ellipsoid.

## 9. Maps

Each A3 sheet carries a north diagram: true, UTM grid, magnetic and mine north, with the
declination, the convergence, the model and its date, and a note on the topography source (a
synthetic terrain model; a real sheet cites its DEM, for example DEMNAS or SRTM, and its vertical
datum). The two small angles are drawn 12 times too large and the sheet says so.

## 10. What is not done

- No adjustment to JKHN control and no BIG velocity model: the epoch effect is quantified, not
  applied.
- No InaGeoid2020 grid in PROJ: EGM2008 stands in, and the difference to the national model is
  not quantified.
- The Segara operation is used outside its area of use; the inclination is illustrative.
