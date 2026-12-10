# External data sources

Public regional context only, never the deposit's data (the deposit is synthetic and
fictional). Files are downloaded by `pgm external` with the pinned SHA-256 below; they are
not committed (see `.gitignore`).

| File | URL | SHA-256 | Retrieved | License |
|---|---|---|---|---|
| `PorCuTX2008.txt` | https://pubs.usgs.gov/of/2008/1155/data/PorCuTX2008.txt | `4c3b05ed53da331dd8ee52b3584cc25d43d674a37c9077bb2197e89a3c957a1c` | 2026-12-10 | USGS-authored, U.S. public domain per USGS policy - to confirm on the landing page (https://pubs.usgs.gov/publication/ofr20081155) |
| `PorCu_meta.txt` | https://pubs.usgs.gov/of/2008/1155/data/PorCu_meta.txt | `da19a86d24c420740b887670a2a4149e7e56cac4ccd74ee4d02cc731de88188c` | 2026-12-10 | USGS-authored, U.S. public domain per USGS policy - to confirm on the landing page (https://pubs.usgs.gov/publication/ofr20081155) |
| `ne_50m_admin_0_countries.zip` | https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip | `5fed433373581fa648920435f937d95f2d3c0200e067409c6478dcdf1b853139` | 2026-12-10 | Public domain (https://www.naturalearthdata.com/about/terms-of-use/) |

Notes:

- `PorCuTX2008.txt` is read as Mac Roman; a grade of 0 means missing; names are stripped.
- Credit: Singer, D.A., Berger, V.I., and Moring, B.C., 2008, Porphyry copper deposits of the
  world: database and grade and tonnage models, 2008: U.S. Geological Survey Open-File
  Report 2008-1155 (citation from background knowledge; confirm on the landing page).
- Natural Earth needs no credit; 'Made with Natural Earth' is optional.
- MRDS is not used (ADR-0006).
