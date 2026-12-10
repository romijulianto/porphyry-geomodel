# Reference grids committed with the repository

Small, public-domain crops that tests and the pipeline need without network access. Nothing
here is deposit data; the deposit is synthetic and fictional.

| File | Source | Retrieved | Licence | SHA-256 |
|---|---|---|---|---|
| `proj/us_nga_egm08_25.tif` | EGM2008 geoid undulation, 2.5 arc-minute grid in the PROJ GeoTIFF layout, from the PROJ data CDN (https://cdn.proj.org/us_nga_egm08_25.tif); crop 113-117 E, 4 S-0 N (96 x 96 cells) | 2026-12-10 | Public domain; the file is tagged "Derived from work by NGA. Public Domain" (EGM2008 is a product of the U.S. National Geospatial-Intelligence Agency) | `ee3a2d37fb9ecdf9614e2a646613c515e778591ad6aab30381a5fd27d9b6381a` |

Notes:

- The crop keeps the georeferencing, the cell registration and the metadata tags of the source
  file (`TYPE=VERTICAL_OFFSET_GEOGRAPHIC_TO_VERTICAL`, target EPSG:3855), so PROJ uses it under
  its original name through the operation "WGS 84 to EGM2008 height (1)". Values were checked
  against the full grid at the synthetic site (identical to 1e-9 m).
- How it was cut: read the window with rasterio (a ranged HTTP read of the CDN file), write it
  with the same tags and a deflate GeoTIFF; no resampling.
- Use: `pgm crs` adds `data/reference/proj` to the PROJ search path (`gis.vertical.grid_dir`).
  A position outside the crop has no geoid value and raises an error; it is never read as zero.
- The Indonesian national geoid, InaGeoid2020, is not included: BIG distributes it on request
  (see `docs/geodesy.md`).
