# ADR-0007: Global mean validation against the nearest-neighbour declustered mean

Status: Accepted (2026-12-10) · Refines spec 001 AC9 ("declustered composite mean")

## Context

AC9 asks that the global mean of the kriged estimates sit within 5 % of the declustered composite
mean. Cell declustering was implemented with the minimum-declustered-mean rule and 16 origin
offsets. In every domain the curve had no interior minimum and the rule chose the largest
candidate cell (200 m), which means cell declustering is not resolving the clustering here: the
halo, supergene, oxide and leached domains are thin, trend-dominated shells drilled on an
irregular pattern. Against that reference only the porphyry hypogene domain passes; against the
nearest-neighbour (polygonal) model, ordinary kriging is within 1.6 % in every domain and
element, and both sit close to the synthetic true mean.

## Decision

The AC9 gate uses the **nearest-neighbour declustered mean** (polygonal declustering over the
same estimated blocks), which is the standard global-bias check in resource estimation practice.
The cell-declustered mean stays in the validation report as a secondary diagnostic, with the
chosen cell size and the note that no interior minimum was found. Because the deposit is
synthetic, the report also shows the true mean per domain, which is the decisive check.

## Consequences

The gate measures estimator bias rather than the weakness of one declustering method. The known
positive bias in the porphyry hypogene domain (OK and NN both above the true mean, caused by the
geological model over-extending the stock, precision 0.77) is reported in
`docs/limitations.md`, not hidden by the gate.
