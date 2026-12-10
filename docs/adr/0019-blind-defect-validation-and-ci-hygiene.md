# ADR-0019: Blind defect validation and CI hygiene

Status: Accepted (2026-12-11) · Spec 004 AC61 to AC63

## Context

The validator was tested on defects injected by the same generator whose catalogue it was written
against, so a high recall said little. The CI used moving action tags, reported no coverage of the
adapters and left the notebooks unrendered (TD-004).

## Decision

1. **Plausibility rules (AC61).** New rules for survey sanity, assay range and units, date logic,
   sample-length outliers, recovery and density bounds, and collars outside the permit. Every
   threshold is in `validation.*` in the configuration with its source in a comment. The drill
   date does not exist in the data, so "received before drilled" is skipped and stated.
2. **A blind set (AC62).** `pgm blind` uses a second injector with its own seed and its own
   catalogue of 22 types (15 with a rule, 7 without). It writes to the git-ignored `data/blind/`.
   Detection means an issue on the injected hole or keys; a false positive is an issue on no
   injected defect. The rules were not changed after the first measurement. Result on the default
   seed: 57 of 83 injected defects found (69 %), 0 false positives, 0 of 26 for the seven types
   without a rule; seed 91 gives the same split. The number measures coverage of a catalogue, not
   general recall: the types with a rule are found every time, the others never. Method, per type
   table and caveats are in `docs/data-quality.md`. The gaps are TD-018.
3. **CI hygiene (AC63).**
   - Every third-party action is pinned to a full commit SHA, with the version in a comment. The
     SHAs came from `gh api`.
   - The tests job gates 85 % on `domain` and `application` as before, and reports coverage of
     `infrastructure` (text, XML artifact, step summary) without a gate: adapters are covered by
     the integration and live tests, and a percentage over mocked code would reward the wrong
     thing.
   - The `postgis` job fails when any test is skipped or fewer than 15 ran, so a missing service
     cannot turn it green.
   - Executed notebooks are published on Pages by `pgm notebooks`, using only `nbformat`, `nbclient`
     and the in-house markdown converter (already installed; `nbconvert` is not used and no
     dependency is added). The step is `continue-on-error` so a notebook failure cannot block the
     site. The repository still stores the notebooks without outputs.

## Consequences

- A reader sees a measured, not a flattering, recall figure, and the list of what is not caught.
- Action updates are deliberate: a new SHA must be looked up and reviewed.
- Pages publishing of notebooks has not been verified from a work branch; it runs on the next
  deploy of `main`.
