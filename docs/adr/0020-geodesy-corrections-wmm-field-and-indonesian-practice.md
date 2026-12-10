# ADR-0020: Geodesy corrections, the WMM field and Indonesian practice

Status: Accepted (2026-12-11) · Supersedes the **Epoch** bullet of ADR-0011, the check sentence of
the **Ground versus grid** bullet and the inclination clause of the **Declination** bullet of
ADR-0012, and the field direction of the **Magnetics** bullet and the "borrow-use" wording of the
**Overlays** bullet of ADR-0013. Spec 004, AC66 to AC68.

## Context

The second review found four things wrong or unsupported in the phase-2 geodesy:

- ADR-0011 reported the WGS 84 to SRGI2013 difference as 0.18 m plus a plate-motion effect of
  "about 0.45 m, rate to verify", and `docs/geodesy.md` added the two to "about 0.63 m". The
  0.18 m comes from PROJ's static route, which reads WGS 84 as DGN95 through a step whose
  parameters are all zero, so it is not a difference between the frames. The 3 cm/yr rate had no
  source.
- ADR-0012 called the 0.1 ppm agreement between the fitted scale and the PROJ combined factor
  "the check", without the uncertainty of the fit. Round trips through the same code were
  presented as accuracy evidence.
- ADR-0012 and ADR-0013 used an illustrative inclination of -26 deg; the magnetic forward model
  ignored the field strength.
- ADR-0013 coded the protection-forest overlay as "no mining", which is not what the law says.

## Decision

- **Datum definition.** SRGI2013 uses ITRF2008 with coordinates at reference epoch 2012.0
  (Peraturan BIG 13/2021, Pasal 1 angka 5,
  <https://peraturan.bpk.go.id/Download/211445/Peraturan%20BIG%20Nomor%2013%20Tahun%202021.pdf>,
  read 2026-12-10). PROJ gives the same frame reference epoch.
- **WGS 84 versus SRGI2013: the static route.** PROJ's best operation at the site is
  `Inverse of DGN95 to WGS 84 (1)` (EPSG:15912, geocentric translations, every parameter zero,
  stated 1 m) followed by `DGN95 to SRGI2013 (1)` (EPSG:9472, seven parameters, stated 0.2 m);
  route accuracy 1.2 m. It moves the site by 0.183 m (dE +0.182, dN +0.024). The report lists the
  steps, marks the null step and calls the result a routing artefact with no physical meaning:
  it is below the route's own stated accuracy.
- **WGS 84 versus SRGI2013: the physical difference** is plate motion since 2012.0. It is
  computed, not assumed, as `v = omega x r` from the Sunda plate pole of the ITRF2008 plate
  motion model, (0.047, -1.000, 0.975) mas/yr (Altamimi, Metivier and Collilieux 2012, JGR 117,
  B07402, doi:10.1029/2011JB008930, as distributed in PROJ's data file `ITRF2008`,
  <https://raw.githubusercontent.com/OSGeo/PROJ/master/data/ITRF2008>, line `<SUND>`, read
  2026-12-11). The paper's own table was not re-read: the publisher and archive copies refused
  automated access. ITRF2014-PMM and ITRF2020-PMM in PROJ have no Sunda plate. BIG describes its
  deformation model at <https://srgi.big.go.id/page/model-deformasi> (read 2026-12-11) but
  publishes no velocity values there. At the site the model gives 31.4 mm/yr toward 111.9 deg
  (E +29.1, N -11.7 mm/yr), so **0.469 m** from 2012.0 to 2026.94 (dE +0.435, dN -0.175). The
  site is treated as a point on the rigid plate: deformation inside the plate and the
  differences between WGS 84 and ITRF realisations are not included. The two numbers are never
  added, and neither is applied to the data.
- **Fit uncertainty.** The Helmert fit reports the standard errors of scale and rotation,
  `sigma0 / sqrt(S)` and `sigma0 / (s sqrt(S))` with `S` the centred spread of the control
  (`domain/helmert.py`): scale 1.0001765 +/- 4.1 ppm, rotation 27.00156 +/- 0.00023 deg
  (0.85 arcsec), sigma0 9.9 mm, 6 degrees of freedom. The PROJ combined factor at the mean collar
  height (1.0001764) lies 0.03 standard errors from the fitted scale: the two agree within the
  uncertainty of five control points, which is the statement the data support, not an agreement
  to 0.1 ppm. The configuration comment now says that the synthetic control was generated with
  scale 1.0001775, 0.25 standard errors from the fit.
- **Consistency, not accuracy.** A forward-then-inverse round trip through the same code is a
  consistency check: it shows that the two directions agree, not that either is right. The CRS
  report, the CLI, the README and the documentation say so.
- **Independent check.** `domain/transverse_mercator.py` codes Krueger's series in the form of
  Karney (2011, J. Geod. 85(8), 475-485, doi:10.1007/s00190-011-0445-3, checked at
  <https://arxiv.org/abs/1002.1417> on 2026-12-11) from the published formulas, without PROJ, and
  re-projects the control points and the reference point. It agrees with PROJ to better than a
  micrometre in position, 1e-10 in point scale and 1e-10 deg in convergence. It checks the PROJ
  call and arithmetic, not the datum. No published control coordinates are used: none were
  verified for a fictional site.
- **Report artefacts.** The legacy shift is printed at centimetre resolution, as one value when
  both ends round alike (no "30.0-30.0 m"), and EPSG area-of-use text no longer ends in a double
  full stop.
- **Magnetic field.** The inclination (-18.999 deg) and total intensity (42080 nT) come from the
  same WMM-2025 query at the site and date as the declination, recorded in `gis.azimuth` with
  the source: the BGS geomagnetic web service,
  <https://geomag.bgs.ac.uk/web_service/GMModels/wmm/2025/?latitude=-1.989&longitude=114.932&altitude=0&date=2026-12-10&format=json>,
  queried 2026-12-10, which also returns the declination of 0.286 deg read earlier from the NOAA
  NCEI calculator (the NCEI API needs a key for the full field). They are the reference of the
  downhole magnetic QC (ADR-0021) and the inducing field of the ground magnetic forward model,
  which now returns nT from SI susceptibility contrasts (`induced_layer_tmi`,
  `dT = F / 2 Theta^2 exp(-kh)(1 - exp(-kt)) chi`), with the declination reduced to UTM grid
  north by the meridian convergence. The susceptibilities (core 0.060, phyllic ring -0.016, dyke
  0.0065 SI) are illustrative, calibrated so that the core alone still peaks near 420 nT in a
  vertical field of the site's intensity.
- **Protection forest.** Open-pit mining is prohibited in Hutan Lindung: UU 41/1999 Pasal 38(4),
  restated by UU 6/2023 (Lampiran, Paragraf 4 Kehutanan, Pasal 36 angka 14). PP 23/2021
  Pasal 92(1)(b) allows only underground mining there and Pasal 94(1) requires a Persetujuan
  Penggunaan Kawasan Hutan (PPKH, forest-area use approval). The overlay, the `ppkh_status` code
  (`OPEN_PIT_PROHIBITED`, replacing `NOT_PERMITTED`), the overlap note and the map legend say so.
  Sources, URLs and access dates are in `docs/indonesian-data-sources.md`.
- **Where real layers come from, and reporting standards.** `docs/indonesian-data-sources.md`
  lists the official portals for permits, forest status, land parcels, base maps and the national
  DEM, each checked on 2026-12-11, and names KCMI 2017, the CPI register and Kepmen ESDM
  1827 K/30/MEM/2018 from official copies. SNI 4726:2019 is named with its title from a Badan
  Geologi publication; it could not be opened at BSN, and the page says so.
- **Location.** The site was chosen for its UTM zone and because it is on land. It lies in the
  Barito Basin (USGS world geologic provinces, province 3804), a sedimentary basin, which is
  geologically implausible for a porphyry. The name and the location are fictional; the site is
  not moved.

## Consequences

The geodesy report gains a steps table, a plate-motion section, standard errors and an
independent projection check; its numbers are regression-tested. `gis.crs.plate_rate_m_per_yr` is
replaced by `plate_pole_mas_per_yr`, `plate_model`, `plate_source`, `datum_definition`,
`utm_zone` and `utm_south`. The magnetic survey configuration replaces the amplitudes in nT and
the illustrative field direction with susceptibility contrasts and a source thickness, so the
synthetic TMI and the targeting statistics change and must be regenerated. A newer plate motion
model with a Sunda plate, or the BIG velocity grid, would replace the rigid-plate figure.
