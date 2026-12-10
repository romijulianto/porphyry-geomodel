# Public data sources for regional context (research notes)

Retrieval date: 2026-12-10. Scope: spec 001 section 6 and ADR-0003. Public data is regional
context only, never the deposit's data. All counts below were computed from the local copies
listed in section 5; file contents were treated as data.

## 1. Summary and recommendation

| # | Source | Usable? | Role in project |
|---|---|---|---|
| 1 | USGS OFR 2008-1155, porphyry copper deposits of the world | Yes, primary | Global grade-tonnage comparison and SE Asian deposit locations (690 deposits; 83 in the 7 SE Asian countries present) |
| 2 | USGS MRDS (CSV bulk file) | Technically yes, but weak for this purpose | Indonesia has 107 records and **zero** with "porphyry" in `dep_type` or `model`. Use only as a cross-check, or drop |
| 3 | Natural Earth 1:10m / 1:50m | Yes | Coastlines and country boundaries for location maps |

Recommendation: build the regional context from OFR 2008-1155 (not MRDS) and draw maps with
Natural Earth. Amend spec 001 section 6 item 2 and record a new ADR superseding the relevant
part of ADR-0003 (it is Accepted, so it is not edited): MRDS has no usable porphyry
classification for Indonesia and becomes optional. The license of the OFR files is the one open
point (section 2.1).

## 2. Sources, URLs, HEAD checks, licenses

HEAD checks were run on 2026-12-10 with `curl -sI(L) --max-time 30`. The pubs.usgs.gov host
(behind Cloudflare) intermittently times out from this machine (curl code 000 on some tries);
re-run a HEAD before concluding that a file is gone.

### 2.1 USGS OFR 2008-1155

- Landing pages: https://pubs.usgs.gov/publication/ofr20081155 (HTTP 200, HTML) and
  https://pubs.usgs.gov/of/2008/1155/ (HTTP 200, HTML). DOI https://doi.org/10.3133/ofr20081155
  redirects (302) to the first one. WebFetch of the landing page returned 403 (bot filter), so the
  page text, bibliographic details and license wording were **not** read by me. The citation
  below (Singer, Berger, Moring, 2008) is from background knowledge: verify it on the page.
- **Correction to the expected URL:** the files are NOT at `.../of/2008/1155/<file>` (HTTP 404).
  They are under `/data/`:

| File | URL | HEAD | Last-Modified |
|---|---|---|---|
| `PorCuTX2008.txt` (tab-delimited) | https://pubs.usgs.gov/of/2008/1155/data/PorCuTX2008.txt | 200, text/plain, no Content-Length sent | 2008-06-06 |
| `PorCuEX2008.xls` | https://pubs.usgs.gov/of/2008/1155/data/PorCuEX2008.xls | 200, 1,869,312 bytes | 2008-06-06 |
| `PorCu_2008_shapefile_package.zip` | https://pubs.usgs.gov/of/2008/1155/data/PorCu_2008_shapefile_package.zip | 200, 28,750 bytes | 2008-06-20 |
| `PorCu_meta.txt` (FGDC metadata) | https://pubs.usgs.gov/of/2008/1155/data/PorCu_meta.txt | 200, text/plain, no Content-Length sent | 2008-06-19 |

  Local copies: xls 1,869,312, zip 28,750, txt 855,711, meta 13,243 bytes (xls and zip match the
  HEAD sizes; the other two had no Content-Length to compare).
- License: **not confirmed from an official page.** USGS-authored publications are generally
  public domain under USGS copyright policy, but I could not fetch that policy page (504) or the
  landing page (403). The only in-file statement is in `PorCu_meta.txt` and it is ambiguous:
  `Access_Constraints: None` / `Use_Constraints: uses constrained`. Action before commit: read
  the landing page by hand and record the exact statement in `data/external/SOURCES.md`.
  Suggested citation (verify): Singer, D.A., Berger, V.I., and Moring, B.C., 2008, Porphyry
  copper deposits of the world: database and grade and tonnage models, 2008: USGS Open-File
  Report 2008-1155.
- The metadata file dates from 2004-2005 (title "porCU", `OFR-2005-xxx`); the data files are the
  2008 release. Do not use the metadata title as a citation.

### 2.2 USGS MRDS

- Landing page: https://mrdata.usgs.gov/mrds/ (WebFetch 403; not read by me).
- Direct data: https://mrdata.usgs.gov/mrds/mrds-csv.zip (HEAD 200, application/zip,
  Content-Length 25,791,223, Last-Modified 2022-08-23, Accept-Ranges bytes). It contains
  `mrds.csv` (137,239,557 bytes) and `mrds.met` (148,639 bytes). The local copy matches the size.
- License: `mrds.met` states `Access_Constraints: none` and `Use_Constraints: none`, plus the usual
  no-warranty notice ("prepared by an agency of the United States Government"). Metadata edition
  20160315. I did not confirm the public domain status from an official web page.

### 2.3 Natural Earth

- Terms: https://www.naturalearthdata.com/about/terms-of-use/ (HEAD 200; read via WebFetch): the
  map data is "in the public domain"; crediting is not required (optional "Made with Natural
  Earth").
- Download page: https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/ (HEAD 200).
- Direct data (all HEAD 200, application/zip):

| File | URL | Content-Length | Last-Modified |
|---|---|---|---|
| ne_10m_admin_0_countries.zip | https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip | 4,930,492 | 2022-05-13 |
| ne_10m_coastline.zip | https://naciscdn.org/naturalearth/10m/physical/ne_10m_coastline.zip | 3,069,451 | 2021-12-08 |
| ne_50m_admin_0_countries.zip | https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip | 799,734 | 2022-05-13 |
| ne_50m_coastline.zip | https://naciscdn.org/naturalearth/50m/physical/ne_50m_coastline.zip | 455,936 | 2021-09-04 |

  Local copies match these sizes. Both 10m folders carry VERSION 5.1.1 (the 50m archives were
  not extracted).

## 3. Findings from the local files

### 3.1 OFR 2008-1155 (`PorCuTX2008.txt`)

- 690 data rows, 43 columns, every row has 43 fields, no embedded newlines. 689 unique
  `DepositID`: ID `284` appears twice (inspect and decide).
- Key fields: `NameDeposit`, `Country`, `CountryCode`, `StateProvince`, `LatitudeDecimal`,
  `LongitudeDecimal` (signed decimal degrees; D/M/S columns also exist), `AgeMY`, `Deposit Age`,
  `Tonnage` (Mt; total production + reserves + resources at the lowest cutoff per the metadata),
  `Copper grade` (%), `Molybdenum grade` (%), `Gold grade` (g/t), `Silver grade` (g/t), `Subtype`
  (`17` porphyry Cu, `20c` Cu-Au, `21a` Cu-Mo; metadata gives the Au/Mo rule),
  `EmpacementDepthkm`, `Minerals`, `Rocks*`, `Ore*`/`Alter*`/`Sulfide*` axes and areas,
  `Comments`, `References`.
- Subtype counts: 17 = 480, 20c = 148 (+1 row written `20c ` with a trailing space), 21a = 61.
- 83 deposits in SE Asia (Vietnam is absent from the file):

| Country | Deposits | With tonnage | Tonnage min / median / max (Mt) | Au > 0 |
|---|---|---|---|---|
| Philippines | 44 | 39 | 5 / 110 / 2,500 | 35 |
| Papua New Guinea | 16 | 9 | 60 / 272.7 / 1,420 | 7 |
| Indonesia | 13 | 6 | 43 / 443.5 / 4,000 | 5 |
| Malaysia | 4 | 2 | 45 / 120.5 / 196 | 2 |
| Thailand | 3 | 1 | 58 | 1 |
| Myanmar | 2 | 1 | 1,700 | 0 |
| Laos | 1 | 1 | 277 | 1 |

- Indonesia (13): Baroi, Batu Hijau, Bulagidun, Ciemas, Grasberg, Hila, Ibu, Kaputusan, Mudik,
  Sassak, Tangse, Tapadaa, Tombulilato. Examples with all grade fields: Batu Hijau (Sumbawa,
  -8.9653, 116.8725, subtype 20c, 1,640 Mt, 0.44 % Cu, 0.35 g/t Au, 0.55 g/t Ag); Grasberg
  (Irian Jaya, -3.8167, 137.2333, 20c, 4,000 Mt, 0.60 % Cu, 0.64 g/t Au, 2 g/t Ag). Others:
  Frieda River (PNG, 1,060 Mt, 0.521 % Cu, 0.31 g/t Au), Mamut (Malaysia, 196 Mt, 0.48 % Cu,
  0.5 g/t Au), Phu Kham (Laos, 277 Mt, 0.51 % Cu, 0.21 g/t Au), Monywa (Myanmar, 1,700 Mt,
  0.37 % Cu).
- Loader quirks (all must be handled):
  1. **Encoding is Mac Roman, not cp1252.** Decoding as cp1252 gives mojibake (`GaspŽ`,
     `Bšrzsšny`) and one undefined byte (U+FFFD with errors="replace"); `mac_roman` gives `Gaspé`,
     `Börzsöny`, `Chang’an`. Use `encoding="mac_roman"`. SE Asian names are plain ASCII, so only
     other regions are affected (15 names with non-ASCII characters).
  2. **Zero means missing.** Grade columns hold 0 when unavailable (Cu = 0 in 268 rows, Au = 0 in
     434, Ag = 0 in 518, Mo = 0 in 461), as the metadata says for Au/Ag. Treat 0 as NaN. `Tonnage`
     is blank in 267 rows (0 in one). `AgeMY` is blank in 60 rows and 0 in 54. `Molybdenum
     grade` is blank in one row. Tonnage can be present while Cu grade is 0 (for example
     Ibu, Baroi have no grade).
  3. Names carry trailing spaces (`Kaputusan `, `Tangse `): strip names and `Subtype`.
  4. Tab-delimited with quoted fields: read with `csv.reader(..., delimiter="\t")` and
     `newline=""`. LF endings, no BOM.
- `PorCuEX2008.xls` is an OLE2 Excel file (magic `d0cf11e0`); I did not parse it (`xlrd` not
  installed). It is redundant with the TXT.
- `PorCu_2008_shapefile_package.zip` holds `PorCu_2008.shp/.shx/.dbf/.prj`. I did not inspect
  its attributes; not needed if the TXT is used.

### 3.2 MRDS (`mrds.csv`)

- 304,632 records, 46 columns, UTF-8, header row, all rows have 46 fields, `dep_id` unique.
  Streamed with `csv.reader` (set `csv.field_size_limit` high; some free-text fields are long).
- Columns: coordinates `latitude`, `longitude` (WGS84 decimal degrees per `mrds.met`; 4,033
  records have no latitude); location `country`, `state`, `county`, `region`; commodity
  `commod1`, `commod2`, `commod3` (names such as "Copper, Gold"); type `dep_type` (filled in only
  37,483 records) and `model` (filled in 16,556; observed values look like "122: Diamond
  placer"); also `dev_stat`, `prod_size`, `ore`, `orebody_fm`, `alteration`, `tectonic`, `ref`.
- **Indonesia: 107 records. Records with "porphyry" in `dep_type` or `model`: 0.** The Indonesian
  `dep_type` is empty in 100 records, then Placer (5), Residual (1), laterite (1). Only 2
  Indonesian records contain "porphyry" anywhere, both in the free-text `ref` field (Ertsberg /
  Grasberg and Batu Hijau). 8 Indonesian records list copper as a commodity.
- Elsewhere in SE Asia, "porphyry" in `dep_type`/`model`: Philippines 5 (of 359), Malaysia 1
  (of 111), Thailand, Laos, PNG, Vietnam 0. Globally 617 records match. Records per country:
  Thailand 253, Laos 244, PNG 82, Vietnam 33.
- Coordinate quality is poor: Ertsberg / Grasberg has latitude **+4.08451** (OFR: -3.8167; the
  sign looks wrong, since the site is south of the equator, which I know from background, not
  from the data), and Batu Hijau is at longitude 117.499 versus 116.8725 in the OFR. One
  Indonesian record has coordinates outside a generous Indonesia bounding box or unparsable.
- Conclusion: for "porphyry occurrences in Indonesia" (spec 001 section 6 item 2) MRDS cannot
  deliver a classified set. A copper-commodity heuristic gives only 8 records. The OFR file (13
  Indonesian deposits with coordinates and grade-tonnage data) is the better source.

## 4. Download plan

Scripted, checksummed, into `data/external/` (large files git-ignored), one `SOURCES.md` row per
file with URL, retrieval date, SHA-256 and license text. HEAD first and compare `Content-Length`
where present; verify SHA-256 after download and fail on mismatch. Load files with fixed
encodings.

| Priority | File | URL | SHA-256 (local copy) | Filter recipe |
|---|---|---|---|---|
| 1 | PorCuTX2008.txt | https://pubs.usgs.gov/of/2008/1155/data/PorCuTX2008.txt | `4c3b05ed53da331dd8ee52b3584cc25d43d674a37c9077bb2197e89a3c957a1c` | `csv.reader(open(p, newline="", encoding="mac_roman"), delimiter="\t")`; strip strings; keep `Country` in {Indonesia, Philippines, Papua New Guinea, Malaysia, Myanmar, Thailand, Laos, Vietnam}; map 0 to NaN for grades; keep Name, Country, State, Lat/Lon decimal, Subtype, AgeMY, Tonnage, Cu, Au, Mo, Ag; resolve duplicate `DepositID` 284 |
| 1 | PorCu_meta.txt | https://pubs.usgs.gov/of/2008/1155/data/PorCu_meta.txt | `da19a86d24c420740b887670a2a4149e7e56cac4ccd74ee4d02cc731de88188c` | Store with the data (field definitions, constraint text); not parsed. Contains a few non-ASCII bytes |
| 2 | ne_10m_admin_0_countries.zip | https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip | `ce1ac7036499a0edd641fbc093cd209a98f96a49d2eca8480aaacad35138a7f6` | Keep the 8 SE Asian countries by name; clip to bbox lon 92..155, lat -12..28 |
| 2 | ne_10m_coastline.zip | https://naciscdn.org/naturalearth/10m/physical/ne_10m_coastline.zip | `bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017` | Clip to the same bbox |
| 3 | ne_50m_admin_0_countries.zip | https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip | `5fed433373581fa648920435f937d95f2d3c0200e067409c6478dcdf1b853139` | Lighter fallback for small maps |
| 3 | ne_50m_coastline.zip | https://naciscdn.org/naturalearth/50m/physical/ne_50m_coastline.zip | `640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde` | Lighter fallback |
| 3 (optional) | PorCuEX2008.xls | https://pubs.usgs.gov/of/2008/1155/data/PorCuEX2008.xls | `8503796262fccc3b3bbcecde81a01560c5b083b224c8b765bc0c696149f10a42` | Skip; the TXT is equivalent |
| 3 (optional) | PorCu_2008_shapefile_package.zip | https://pubs.usgs.gov/of/2008/1155/data/PorCu_2008_shapefile_package.zip | `0a2a5fb562030758d5ad091274f2030edf3036a48eb89a56fcc45d92485a9f50` | Skip; the TXT has coordinates |
| 4 (optional) | mrds-csv.zip | https://mrdata.usgs.gov/mrds/mrds-csv.zip | zip `31be4baaa86b082787bc74989146183db21badf7157db39b3f0a6fe0b38a5477` (25,791,223 bytes); inner `mrds.csv` `ac1b70dcc8159ad4a691739f62c13ec738af3453f4840db7fafe4ed1c1253e37`; inner `mrds.met` `1848b57dd33d6f8cd3d2235b4c31e25e11d69a025cce6c95d5e963ff004f187a` | Stream with `csv.reader` and `csv.field_size_limit(10**8)`; keep `country == "Indonesia"` (107 rows). Do not rely on `dep_type`/`model` for porphyry; a cross-check by copper in `commod1..3` gives 8 rows with unreliable coordinates. Recommend not downloading it for the MVP (25.8 MB zip, 137 MB unzipped, little value) |

Notes: reading the shapefiles needs a geo library, which is a new dependency and needs the
owner's confirmation; the OFR TXT needs only the standard library. The SHA-256 values are of the
local copies; upstream files may be republished (Natural Earth releases, MRDS editions), so a
changed hash means "review and update the pin", not necessarily tampering.

## 5. Local copies analysed

Folder (a local scratch folder):
`dl1155\` (OFR files), `dlmrds\` (`mrds-csv.zip`, `x\mrds.csv`, `x\mrds.met`), `dlne\` (four
Natural Earth zips). This folder is temporary; re-download per section 4.

## 6. Open points and blockers

1. OFR 2008-1155 license not confirmed from an official page (landing page 403 to automated
   fetch; USGS copyright page 504). The owner reads it once and records the wording.
2. MRDS has no porphyry classification for Indonesia: spec 001 section 6 item 2 and ADR-0003
   need a superseding decision (OFR becomes the sole deposit source).
3. OFR `DepositID` 284 is duplicated; Vietnam has no deposits in OFR 2008-1155.
4. Mac Roman encoding and zero-as-missing must be handled in the loader.
5. Parsing of the `.xls` and of the shapefile attributes was not verified.
