# ADR-0006: Public data narrowed to USGS OFR 2008-1155 and Natural Earth

Status: Accepted (2026-12-10) · Supersedes ADR-0003 in part (the MRDS source) and spec 001 §6 item 2

## Context

Verification on 2026-12-10 (`docs/research/public-data-sources.md`) found that MRDS holds 107
Indonesian records and none classified as porphyry in `dep_type` or `model`; its coordinates for
known porphyry deposits disagree with USGS OFR 2008-1155 by tens of kilometres or more. OFR
2008-1155 holds 690 porphyry deposits (83 in South-East Asia, 13 in Indonesia) with tonnage and
Cu, Au, Mo, Ag grades. Its data files live under `https://pubs.usgs.gov/of/2008/1155/data/`.

## Decision

- Regional deposit data come only from USGS OFR 2008-1155 (`PorCuTX2008.txt`, read as Mac Roman,
  tab-delimited; zero grade means missing; strip trailing spaces), downloaded by script with the
  SHA-256 values recorded in the research note. MRDS is not used.
- Natural Earth (public domain) supplies countries and coastline for location maps.
- `data/external/SOURCES.md` records each URL, checksum, retrieval date and license. OFR 2008-1155
  is a USGS-authored publication; USGS policy treats such works as U.S. public domain, but the
  in-file metadata is ambiguous, so the license line stays marked "to confirm on the landing page"
  until the owner reads it there, and the README credits the authors in full either way.

## Consequences

The grade-tonnage comparison (AC10) and the regional map use one consistent source. Fewer
regional points appear on the Indonesia map; that is accurate rather than a gap.
