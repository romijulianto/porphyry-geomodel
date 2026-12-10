# ADR-0003: Synthetic deposit data plus public regional data

Status: Accepted (2026-12-10)

## Context

Real drillhole databases belong to companies and are confidential. Open drillhole releases exist
but rarely come with QA/QC, a consistent lithology scheme and a license that allows
redistribution in a public repository. Kaggle hosts few relevant geology datasets, its API needs
the owner's credential, and licenses vary per dataset.

## Decision

- The deposit is **synthetic and fictional**, produced by a seeded, documented generator that
  encodes porphyry Cu-Au geology (stock, host sequence, late dyke, weathering profile, grade
  trends, correlated lognormal residuals) and injects realistic defects and QA/QC failures with a
  manifest. Because the true grade field is known, estimation error is measured directly.
- **Public data is used for regional context only**: USGS porphyry copper deposits of the world
  (OFR 2008-1155) and MRDS, both public domain, and Natural Earth. Downloads are scripted with
  checksums; `data/external/SOURCES.md` records URL, license and retrieval date. If a source is
  unavailable, use the next one listed in spec 001 §6 and record the change.
- No Kaggle, no credentials, no scraping behind logins, and no data attributed to a real company.

## Consequences

Results demonstrate method, not a real resource; the README, maps and report state this. The
generator itself becomes a reusable test-data tool for validation and estimation code.
