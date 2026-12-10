# Indonesian practice: where the real layers come from, the rules and the standards

Every layer in this repository is **synthetic and the location is fictional**. This page says
where a real project in Indonesia would get each layer, which rule the protection-forest overlay
encodes, and which reporting standards apply. Every source below was opened on the date given;
where a site could not be reached, the page says so instead of guessing. Portals move and
regulations change: check again before real work. Decision: ADR-0020.

## 1. Where the real layers come from

Checked on 2026-12-11 (HTTP status of the page, and what it showed to an anonymous visitor).

| Layer in this repository | Real source | URL | Status on 2026-12-11 |
|---|---|---|---|
| Permit (`permit_boundary_pl`), neighbouring permit | Ministry of Energy and Mineral Resources (ESDM), Directorate General of Minerals and Coal: MOMI (Minerba One Map Indonesia), an ArcGIS portal | <https://momi.minerba.esdm.go.id/gisportal/home/> | Reachable. Anonymous users see only WIUP auction items (for example the public `Lelang_19_Point` service); the other service folders return "Token Required" |
| Permit records | MinerbaOne (Sistem Digital Terpadu Minerba), which replaced MODI | <https://minerbaone.esdm.go.id/> | Reachable |
| Permit records (former) | MODI (Minerba One Data Indonesia) | <https://modi.esdm.go.id/> | Reachable, but the page announces that the service closed (Dirjen Minerba circular dated 29 August 2025) and moved to MinerbaOne |
| ESDM geoportal | ESDM one-map portal | <https://geoportal.esdm.go.id/> | Reachable, but showed "SISTEM SEDANG DALAM PERBAIKAN" (under maintenance) |
| Forest-area status (`land_forest_pl`) | Ministry of Forestry, planning geoportal (data producer named on the service: Direktorat Pengukuhan Kawasan Hutan): forest-area map (IGT Peta Kawasan Hutan 1:250 000, "sampai dengan bulan Juni tahun 2026"; fields include the forest function `FUNGSIKWS` and the decree numbers and dates `NOSKKWS`, `TGLSKKWS`, `NOSKTAP`, `TGLSKTAP`); PPKH layers `PPKH_AR_50K_012026` and `PPKH_OPNTEKS_AR_50K` on the same server | <https://geoportal.planologi.kehutanan.go.id/> (service `Peta_Interaktif_2026/KWSHUTAN_AR_250K/MapServer`) | Reachable |
| Forest-area status (portal) | SIGAP Kehutanan (Sistem Informasi Geospasial Kementerian Kehutanan): interactive map, thematic downloads with verification, metadata, PIPPIB | <https://sigap.kehutanan.go.id/> | Reachable |
| Forest-area status (former addresses) | SIGAP and geoportal of the former KLHK | `sigap.menlhk.go.id`, `geoportal.menlhk.go.id` | Not reachable on 2026-12-11 (the host names did not resolve) |
| Land parcels (`land_parcel_pl`) | Ministry of Agrarian Affairs and Spatial Planning / National Land Agency (ATR/BPN): BHUMI, "peta interaktif pertanahan" | <https://bhumi.atrbpn.go.id/> | Reachable |
| Base maps (RBI topographic maps) and national geospatial data | Badan Informasi Geospasial (BIG): Ina-Geoportal | <https://tanahair.indonesia.go.id/portal-web/> | Reachable. A JavaScript application: its content could not be read without a browser; its code defines download routes for DEMNAS, BATNAS and printed RBI at 1:25 000, 1:50 000 and 1:250 000 |
| One Map Policy (Kebijakan Satu Peta) | BIG, under Perpres 9/2016 ("151 Peta Tematik" across 7 themes) | <https://onemap.big.go.id/> | Reachable |
| National DEM (the synthetic DTM here) | BIG: DEMNAS, 0.27 arc-second, vertical datum EGM2008, built from IFSAR (5 m), TerraSAR-X (5 m) and ALOS PALSAR (11.25 m) with mass points | Product page <https://big.go.id/content/produk/demnas>; download <https://tanahair.indonesia.go.id/portal-web/unduh/demnas> | Product page reachable and read. Download page reachable, but its content and whether it needs a login could not be confirmed |
| Datum and deformation model | BIG: SRGI. The deformation model grids Ina-CORS and geodetic control vectors by kriging at 0.1 deg spacing, reference "SRGI2013 epok 2012.0"; no velocity values are published in text | <https://srgi.big.go.id/page/model-deformasi> | Reachable |

DEMNAS uses EGM2008 as its vertical datum, the same as the heights in this repository
(`docs/geodesy.md`, section 2), so a DEMNAS tile and the project RL differ only by the 1000 m RL
offset and the accuracy of each.

## 2. The protection-forest rule

The synthetic overlay `HL` (protection forest, Hutan Lindung) is coded `OPEN_PIT_PROHIBITED`, not
"no mining":

- **UU 41/1999 (Kehutanan), Pasal 38 ayat (4):** "Pada kawasan hutan lindung dilarang melakukan
  penambangan dengan pola pertambangan terbuka." (Open-pit mining is prohibited in protection
  forest.) Source: <https://peraturan.bpk.go.id/Download/33873/UU%20Nomor%2041%20Tahun%201999.pdf>,
  page -15-, read 2026-12-11.
- **Current wording, UU 6/2023** (Penetapan Perppu 2/2022 Cipta Kerja), Lampiran, Paragraf 4
  Kehutanan, Pasal 36 angka 14, amending Pasal 38: "Pada Kawasan Hutan Lindung dilarang dilakukan
  penambangan dengan pola pertambangan terbuka." Source:
  <https://peraturan.bpk.go.id/Download/302681/UU%20Nomor%206%20Tahun%202023.pdf>, pages -193- to
  -194-, read 2026-12-11. The PDF is a scan; the quotation is its text with obvious OCR errors
  corrected.
  UU 19/2004 did not amend Pasal 38
  (<https://jdih.kemenkeu.go.id/download/e92b6cf4-632b-4723-aae6-621beff9f69b/19TAHUN2004UU.pdf>).
- **Underground mining** is the only mining allowed in protection forest, under an approval:
  PP 23/2021, Pasal 92 ayat (1) huruf b ("dalam Kawasan Hutan Lindung
  hanya dapat dilakukan penambangan dengan pola pertambangan bawah tanah"), and Pasal 94 ayat (1)
  ("...dilakukan berdasarkan Persetujuan Penggunaan Kawasan Hutan"): the Persetujuan Penggunaan
  Kawasan Hutan (PPKH, forest-area use approval) is defined in Pasal 1 angka 32. Pasal 280 huruf b makes open-pit mining
  in protection forest a ground for revoking the approval, and Pasal 301 huruf c revokes PP
  24/2010, the regulation of the former borrow-use permit (IPPKH). Source:
  <https://peraturan.bpk.go.id/Download/154528/PP%20Nomor%2023%20Tahun%202021.pdf>, read
  2026-12-11. PP 8/2026, which amends PP 23/2021, only inserts Pasal 293A according to its BPK
  abstract (<https://peraturan.bpk.go.id/Details/347927/pp-no-8-tahun-2026>, read 2026-12-11).
- **Not verified:** reports of a fourth amendment to the forestry law in preparation were seen in
  search results only and were not checked at the DPR.

## 3. Reporting standards

| Standard | What it covers | Source (read 2026-12-11) | Status |
|---|---|---|---|
| **KCMI 2017** (Kode Komite Cadangan Mineral Indonesia) | Public reporting of exploration results, mineral resources and mineral reserves; aligned with the CRIRSCO template. "Effective since 1st November 2017 and To be Mandatory by 1st November 2019"; compiled by the joint KCMI committee of IAGI and PERHAPI | <https://kcmi.or.id/>, <https://kcmi.or.id/pdf/kode_kcmi_2017.pdf> | Verified. The site offers the 2011 and 2017 codes; no newer edition was found (which is not proof that none exists) |
| **CPI** (Competent Person Indonesia) | A member of PERHAPI or IAGI registered as a CPI; a bachelor's degree in earth science and at least five years of relevant experience | <https://kcmi.or.id/competent-person-indonesia/about-cpi> | Verified |
| **Kepmen ESDM 1827 K/30/MEM/2018** | "Pedoman Pelaksanaan Kaidah Teknik Pertambangan yang Baik" (good mining practice), 7 May 2018. Requires resource and reserve estimates by an "Orang yang Berkompeten (Competent Person)" holding a competency certificate, with at least five years with the same commodity; refers to SNI 4726:2011 "dan perubahannya" for minerals and SNI 5015:2011 for coal. It does not name KCMI | <https://jdih.esdm.go.id/storage/document/Keputusan%20Menteri%20ESDM%20Nomor%201827%20K%2030%20MEM%202018.pdf> | Verified as published. Whether it is still in force was not verified |
| **SNI 4726:2019** | "Pedoman Pelaporan Hasil Eksplorasi, Sumber Daya, dan Cadangan Mineral" (title as cited by Badan Geologi) | Cited in Badan Geologi, Neraca 2022, <https://geologi.esdm.go.id/storage/publikasi/r27Mld7QWMfhjbtCdhQCtmqjUUM7C0MZqZPLSyQi.pdf> | Partly verified: the title comes from a Badan Geologi publication. The standard itself could not be opened at BSN (the SNI access site needs a login, another BSN site timed out and the catalogue entry returned 404) |

The illustrative resource report of this repository is not a public report under any of these;
it says so at its top.

## 4. The location

The site (about 114.93 E, 1.99 S, UTM zone 50S) was chosen because it lies in the UTM zone the
project wanted and on land. It is **not** a porphyry setting: the point lies inside the Barito
Basin, province 3804 of the USGS world geologic provinces (Osmonson and others, 2000,
<https://doi.org/10.5066/P9RMSU2R>, read 2026-12-11), about 65 km from the province edge, next to
the Meratus High (3819) and the Sunda Platform (3835). A sedimentary basin is geologically
implausible for a porphyry Cu-Au deposit. The prospect name (Bukit Hijau) and the location are
fictional; any overlap with real tenements, forest areas or communities is coincidental. The site
is kept where it is so that the coordinate chain and the maps stay comparable between phases.
