# Geodesy and the CRS chain (Indonesian context)

All data in this repository are **synthetic and the location is fictional**. This page explains
the coordinate chain the pipeline uses and why. The numbers below are computed by
`uv run pgm crs` and written to `outputs/crs/geodesy_report.md` and `crs_report.md`; they are
the values of the default configuration at UTM 50S E 270000, N 9780000 (about 114.93 E, 1.99 S,
interior Central Kalimantan, fictional). Decisions: ADR-0011, ADR-0012 and ADR-0013, corrected by
ADR-0020 (geodesy, magnetic field, Indonesian practice) and ADR-0021 (the survey data path).

**About the location.** The site was chosen because it lies in UTM zone 50S and on land. It is
not a porphyry setting: it lies inside the Barito Basin (USGS world geologic provinces, province
3804), a sedimentary basin, which is geologically implausible for a porphyry Cu-Au deposit. The
prospect name and the location are fictional. Sources: `docs/indonesian-data-sources.md`.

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

SRGI2013 uses the global frame ITRF2008 with coordinates at reference epoch 2012.0 (Peraturan
BIG 13/2021, Pasal 1 angka 5,
<https://peraturan.bpk.go.id/Download/211445/Peraturan%20BIG%20Nomor%2013%20Tahun%202021.pdf>,
read 2026-12-10); PROJ gives the same frame reference epoch. Two different things are called
"the difference between WGS 84 and SRGI2013", and they must not be added:

- **The static PROJ route is a routing artefact.** PROJ's best operation at the site is
  `Inverse of DGN95 to WGS 84 (1)` (EPSG:15912: geocentric translations, every parameter zero,
  stated accuracy 1 m) followed by `DGN95 to SRGI2013 (1)` (EPSG:9472, seven parameters, stated
  0.2 m); route accuracy 1.2 m. It moves the site by 0.183 m (dE +0.182 m, dN +0.024 m). The
  first step is null: it reads WGS 84 coordinates as DGN95, so the 0.183 m is the DGN95 to
  SRGI2013 shift. It is below the route's own stated accuracy and has **no physical meaning**.
  The geodesy report lists the steps and marks the null one.
- **The physical difference is plate motion since 2012.0.** SRGI2013 coordinates are fixed at
  epoch 2012.0; a fix in a current WGS 84 realisation or in ITRF is in a frame not attached to the
  Sunda plate, so the site has moved in it since then. The rate is computed as `v = omega x r`
  (`domain/plate_motion.py`) from the Sunda plate pole of the ITRF2008 plate motion model,
  (0.047, -1.000, 0.975) mas/yr (Altamimi, Metivier and Collilieux 2012, JGR 117, B07402,
  doi:10.1029/2011JB008930, as distributed in PROJ's data file `ITRF2008`,
  <https://raw.githubusercontent.com/OSGeo/PROJ/master/data/ITRF2008>, line `<SUND>`, read
  2026-12-11; the paper's table itself was not re-read because the publisher and archive copies
  refused automated access). At the site: **31.4 mm/yr toward 111.9 deg** (E +29.1, N -11.7
  mm/yr), so **0.469 m** from 2012.0 to the survey epoch 2026.94 (dE +0.435 m, dN -0.175 m). PROJ's
  own Helmert with the same pole gives the same displacement. This is a rigid-plate value:
  deformation inside the plate and the small differences between WGS 84 and ITRF realisations
  are not included. BIG's deformation model
  (<https://srgi.big.go.id/page/model-deformasi>, read 2026-12-11) grids Ina-CORS and control
  velocities but publishes no values in text, so it could not be compared.
- Neither number is applied to the data. Real control is tied to the national network (JKHN,
  InaCORS) or brought to epoch 2012.0 with the BIG deformation model.

## 2. Vertical datum

- Elevation in every layer is **orthometric height H** above the geoid. GNSS measures
  **ellipsoidal height h**. They differ by the geoid undulation N: `h = H + N`.
- The geoid is **EGM2008** (EPSG:3855) through PROJ, grid `us_nga_egm08_25.tif` from
  `cdn.proj.org`. The repository holds a 96 x 96 cell crop around the site
  (`data/reference/proj`, source, checksum and public-domain status in
  `data/reference/SOURCES.md`) so tests and CI never need the network.
- At the site **N = +47.667 m** (stated accuracy of the operation 0.113 m). The mean collar
  elevation H = 451.11 m is therefore h = 498.78 m; a GNSS height used as an elevation
  without subtracting N would be 47.7 m too high. Collars are now delivered with `h` and
  converted with `H = h - N` on load (section 6).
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
| Elevation factor R / (R + h), R = 6356.8 km | 0.9999215 | -0.078 m |
| Combined (at the mean collar height) | **1.0001764** | **+0.176 m** |

The mine grid is **ground-scaled**: distances measured on the ground are the mine-grid
distances, so mine to UTM multiplies by about 1.0001764 (17.6 cm per km of ground distance). The
combined factor depends on the height used: the elevation factor changes by 0.16 ppm per metre. A
grid-scaled mine grid (scale 1) agrees with the UTM grid but disagrees with tape and
total-station distances by the same amount. The choice is recorded in ADR-0012.

## 4. The mine grid is fitted, not declared

The mine grid is a **2D Helmert (4-parameter) transformation** fitted by least squares to five
synthetic control points surveyed in both systems (centimetre survey noise; generated with
rotation 27 deg and scale 1.0001775). The fit gives:

| Parameter | Value | Standard error (1 sigma) |
|---|---|---|
| Rotation, mine north from UTM grid north, clockwise | 27.00156 deg | 0.00023 deg (0.85 arc-sec) |
| Scale | 1.0001765 | 4.1 ppm |
| Residual RMS / sigma0 / degrees of freedom | 7.7 mm / 9.9 mm / 6 | |

The standard errors are sigma0 propagated through the adjustment, `sigma0 / sqrt(S)` for the
scale and `sigma0 / (s sqrt(S))` for the rotation, with `S` the centred spread of the control
(`domain/helmert.py`). The PROJ combined factor at the mean collar height (1.0001764) lies 0.03
standard errors from the fitted scale, and the generating scale 0.25: both agree with the fit
**within its uncertainty**, which is all five control points can show (an agreement "to 0.1 ppm"
would claim forty times more than the fit supports). An error common to all control points does
not show in these numbers. The table of residuals is in `geodesy_report.md`. The fitted transform
is anchored at the deposit centre (mine 10000 / 20000 = UTM 270000.003 / 9780000.006). The
control table is synthetic: the residuals are the noise put in, not a field result.

**Published form (spec 005 B, AC90).** The fitted grid is written to `gis/mine_grid/` as a JSON
definition (parameters, standard errors, control points and residuals), a WKT2 engineering CRS and
a PROJ pipeline from EPSG:9490; `docs/interoperability.md` says how to set it up in a mining
package. The standard error of the translation parameters at the mine-grid origin is large (0.09 m
at the default control) because the origin lies far from the control; the position of the reference
point at the deposit centre has a standard error of 4.4 mm per component.

### Consistency checks and the independent check

- **Round trips are consistency checks, not accuracy checks.** Mine -> UTM -> WGS 84 -> UTM ->
  mine returns every collar to within 0.0001 mm, and a delivered collar converted to the mine
  grid and back returns its easting, northing and ellipsoidal height. That shows the two
  directions agree; it cannot show that either is right. The accuracy of a position comes from
  the survey and from the stated accuracy of each operation (1.2 m for the WGS 84 route, 0.113 m
  for the geoid).
- **Independent check.** `domain/transverse_mercator.py` codes Krueger's series in the form of
  Karney (2011, "Transverse Mercator with an accuracy of a few nanometers", J. Geod. 85(8),
  475-485, doi:10.1007/s00190-011-0445-3, checked at <https://arxiv.org/abs/1002.1417> on
  2026-12-11) from the published formulas, without PROJ, on the WGS 84 ellipsoid that EPSG gives
  SRGI2013. It re-projects the five control points and the reference point from the geographic
  positions PROJ returns: positions agree to better than 0.001 mm, point scale to 1e-10 and
  convergence to 1e-10 deg. This checks the PROJ call (ellipsoid, zone, false origin, axis
  order) and its arithmetic. It cannot catch a wrong datum or a wrong control point, since both
  implementations use the same EPSG definition. No published control coordinates are used: none
  were verified for this fictional site.

## 5. Azimuth chain

```
instrument (magnetic or gyro)  ->  true  ->  UTM grid  ->  mine grid
    true = magnetic + declination        grid = true - convergence        mine = grid - rotation
```

| Item | Value | Source |
|---|---|---|
| Declination | +0.286 deg east (+/- 0.293, -0.0105 deg/yr), WMM-2025, 2026-12-10 | NOAA NCEI geomagnetic calculator API, queried for the site; verified |
| Inclination | -18.999 deg (+7.0 arc-min/yr) | same WMM-2025 query, BGS geomagnetic web service (below) |
| Total field | 42080 nT (-13.4 nT/yr) | same query |
| Grid convergence | +0.0718 deg | pyproj `meridian_convergence` (grid north lies east of true north) |
| Mine-grid rotation | 27.0016 deg | the Helmert fit |

Inclination and total field: BGS geomagnetic web service, WMM-2025, 1.989 S 114.932 E, altitude
0, 2026-12-10,
<https://geomag.bgs.ac.uk/web_service/GMModels/wmm/2025/?latitude=-1.989&longitude=114.932&altitude=0&date=2026-12-10&format=json>,
which returns D 0.286, I -18.999, F 42080 nT and the secular variation above, the same
declination as the NCEI calculator (whose API needs a key for the full field). They are recorded
in `gis.azimuth` with the date, model and source, like the declination, and used twice: as the
reference of the downhole magnetic QC (section 6) and as the inducing field of the ground
magnetic forward model (`induced_layer_tmi`: induced magnetisation of SI susceptibility contrasts
in the WMM field, the declination reduced to UTM grid north by the convergence). The
susceptibilities themselves (core 0.060, phyllic ring -0.016, dyke 0.0065 SI) are illustrative.

Example: a magnetic reading of 315.000 deg is 315.286 true, 315.214 grid and 288.213 mine; a
gyro reading of 315.000 deg is 314.928 grid and 287.927 mine. In magnetite-rich porphyry the
rock itself distorts the field far more than the model declination or its uncertainty, so a
magnetic downhole tool or compass is unreliable there and a **gyro (true-north) survey is
preferred**. The declination is a configured input (`gis.azimuth`) with its date and source; it
changes with time and with the model, so re-read it at every survey.

## 6. The survey data path: what the surveyors deliver

The raw tables hold what a mine surveyor and a downhole survey contractor hand over, not mine-grid
numbers (ADR-0021). The conversion happens on load, in `CsvDrillholeRepository`, through the
same fitted transformation, geoid and azimuth chain as above, so desurvey and compositing still
receive `x_mine`, `y_mine`, `z_rl` and mine-grid azimuths.

**Collars** (`collar.csv`): `survey_method` (`RTK_GNSS`, stated 0.02 m horizontal and 0.03 m
vertical; `DGPS`, 0.5 m and 1.0 m), `easting` and `northing` on SRGI2013 / UTM 50S (EPSG:9490)
as the primary position, `ellipsoidal_height_m`, `epoch` (decimal year of the pickup) and
`accuracy_m`, `accuracy_v_m`. On load: `x_mine`, `y_mine` by the inverse Helmert transformation,
`H = h - N` with N from EGM2008 at the collar, `z_rl = H + 1000`. The default data have 104 RTK
and 18 DGPS rows. The fixes carry no position error of their own and no epoch is applied
(TD-020).

**Downhole surveys** (`survey.csv`): `instrument` (`MAG_SS` magnetic single-shot, `MAG_MS`
magnetic multishot, `GYRO_NS` north-seeking gyro), `north_ref` (`MAG`, `TRUE`, `GRID` or
`MINE`), `survey_date`, `declination_applied` (the WMM declination of the survey date for `MAG`
readings) and, for magnetic tools, the total field `mag_field_nt` and field dip `mag_dip_deg`
the tool saw. On load every azimuth is converted to the mine grid; the reading and its reference
stay in `azimuth_raw` and `north_ref_raw`. Default data: 36 gyro, 42 multishot and 42
single-shot holes (two holes have no survey).

**Magnetite disturbance and its fallback.** In the potassic core (magnetite-bearing in this
deposit model) a magnetic station is disturbed with probability 0.6 by a field vector of random
direction (600 to 5000 nT). A station whose total field departs from the WMM reference of its date
by more than 300 nT, or whose field dip departs by more than 0.5 deg, raises the curation query
`interpolate_disturbed_magnetic_azimuth`: its dip is kept and its azimuth is **interpolated** in
depth between the nearest undisturbed stations, and a gyro re-survey is requested. A hole with no
undisturbed station uses its planned azimuth with `survey_confidence = LOW`. Interpolation and
not quarantine, because the dip comes from the accelerometers and is unaffected, and because a
hole whose deeper stations are all disturbed would otherwise have nothing to desurvey. Default
data: 47 disturbed stations, 44 detected and interpolated; a disturbance at right angles to the
field changes the azimuth but hardly the field or dip, and three stations pass the QC, the
largest with an azimuth error of 0.96 deg (TD-021).

## 7. Legacy datums at the site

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
  operation: they prove wiring and sign (a consistency check), not the accuracy.
- **Two ID74 shifts, two quantities.** The table above is the *datum* shift: the site's ID74
  latitude and longitude read as SRGI2013, both positions projected on the same WGS 84 UTM grid
  (29.04 m). The collar table of `crs_report.md` is the *grid* shift: ID74 / UTM 50S grid numbers
  read as SRGI2013 / UTM 50S grid numbers (29.96 m). ID74 / UTM 50S is projected on the Indonesian
  National Spheroid (a = 6,378,160 m, 23 m larger than WGS 84), and at about 230 km west of the
  central meridian the same latitude and longitude land about 1.1 m apart on the two grids
  (-0.83 m easting, -0.74 m northing, checked with pyproj). That vector adds to the datum vector
  (-28.85 m, -3.27 m) and gives the 29.96 m. Both numbers are right for what they measure; a
  legacy *map* read off its grid is misplaced by the grid shift.

## 8. Permit polygon (WIUP/IUP practice)

The fictional permit is rectilinear on SRGI2013: every side runs along a parallel or a meridian,
corners are listed clockwise from the south-west in degrees, minutes and seconds
(`gis.permit.vertices_dms`), and the area is **geodesic, in hectares** (484.10 ha; the UTM grid
gives 484.35 ha, +0.051 %). Edges are densified along the graticule so the map polygon follows
the parallels instead of cutting across them. The only regulation this project names is
PP 96/2021, confirmed at `peraturan.bpk.go.id` as the framework for mineral and coal mining;
the format of a real permit follows the current ESDM rules (verify).

## 9. Synthetic overlays

Forest-area status (including a forest-area use approval, PPKH-style, case), a spatial plan
(RTRW-style), a neighbouring permit and TM-3 land parcels are **synthetic**, labelled as such in
every layer title, and form the GeoPackage layers `land_forest_pl`, `land_spatialplan_pl`,
`land_neighbourpermit_pl`, `land_parcel_pl` and the table `permit_overlap_tbl`
(`outputs/permit/permit_overlaps.md`):

| Category | Class | Overlap (ha) | % of permit |
|---|---|---|---|
| forest_area | HPT, PPKH required and not held | 37.48 | 7.7 |
| forest_area | HP, PPKH held (synthetic case) | 27.37 | 5.7 |
| forest_area | HL, open-pit mining prohibited | 25.15 | 5.2 |
| forest_area | APL, outside the forest area | 394.11 | 81.4 |
| spatial_plan | MIN / PROT / PLANT / not zoned | 211.01 / 22.24 / 109.29 / 141.55 | 43.6 / 4.6 / 22.6 / 29.2 |
| neighbour_permit | IUP_EXP | 13.81 | 2.9 |
| land_parcel | COMMUNITY / PLANTATION_LEASE | 10.17 / 13.14 | 2.1 / 2.7 |

Zones of one kind do not overlap, so the forest and plan rows each add up to the permit area
(484.10 ha). Intersections are computed with shapely on the UTM grid and measured on the
ellipsoid.

The protection-forest class (Hutan Lindung) is coded `OPEN_PIT_PROHIBITED`: UU 41/1999 Pasal
38(4), restated by UU 6/2023, prohibits open-pit mining there, and PP 23/2021 Pasal 92(1)(b)
allows only underground mining, under a forest-area use approval (PPKH, Pasal 94(1)). Where the
real forest, permit, parcel, base-map and DEM layers come from, with the sources and access dates,
is in `docs/indonesian-data-sources.md`.

## 10. Maps

Each A3 sheet carries a north diagram: true, UTM grid, magnetic and mine north, with the
declination, the convergence, the model and its date, and a note on the topography source (a
synthetic terrain model; a real sheet cites its DEM, for example DEMNAS, whose vertical datum is
EGM2008, or SRTM). The A3 legend labels the protection forest "open-pit mining prohibited" and
spells PPKH out once (Persetujuan Penggunaan Kawasan Hutan). The two small angles are drawn 12
times too large and the sheet says so. The angles come from this report's own numbers:
`pgm maps` writes them to `outputs/maps/orientation.json`, which the QGIS build script reads.

Every sheet is drawn at a standard scale (1:1,000 to 1:100,000 in the 1-2-5 series plus 1:2,500
and 1:25,000), with grey SRGI2013 / UTM zone 50S grid lines at 4 to 5 cm spacing on paper and a blue
dashed SRGI2013 graticule labelled in degrees, minutes and seconds; the title block names the CRS
(EPSG:9490), the datum (SRGI2013, ITRF2008 epoch 2012.0), the projection (Transverse Mercator, zone
50S, central meridian 117 deg E) and the graticule CRS (EPSG:9470). ADR-0032 has the decisions.

## 11. What is not done

- No adjustment to JKHN control and no BIG velocity model: the plate motion since 2012.0 is
  quantified from a rigid-plate model, not applied (TD-012).
- No InaGeoid2020 grid in PROJ: EGM2008 stands in, and the difference to the national model is
  not quantified (TD-012).
- The Segara operation is used outside its area of use (TD-012).
- Delivered collar fixes carry no simulated position error (TD-020); the magnetic survey QC
  misses disturbances at right angles to the field, and the declination of surveys before 2025.0
  is extrapolated backwards from the WMM-2025 query (TD-021).
