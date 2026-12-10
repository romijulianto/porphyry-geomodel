# ADR-0009: Parent block and search from a kriging neighbourhood analysis; contact boundary

Status: Accepted (2026-12-10) · Spec 003 AC29-AC31 · Refines the estimation support of the
Phase 3 implementation (10 m blocks, 2 x 2 x 2 discretisation, hard boundaries)

## Context

The first estimation release kriged every 10 m block directly, about a ninth of the 90 m drill
spacing, with a discretisation and a neighbourhood that were not tested, and with hard boundaries
between every domain. The stock domain carried a positive bias (the modelled stock is
over-extended, TD-007). The validation compared block estimates with the true grade at the block
centre (point support) and the swaths included blocks far from any data.

## Decision

**Kriging neighbourhood analysis (AC29).** Four sequential sweeps, pooled over POR_HYP and
HALO_HYP (Cu), each scored on the same seeded test positions:

1. Parent block size, 10 to 60 m in plan at the 10 m bench height, on well-informed positions
   (sub-blocks within 30 m of a composite): the candidates with a mean slope of regression of at
   least 0.9 compete on mean kriging efficiency; the smallest within 0.005 of the best wins.
2. Largest neighbourhood (8 to 32 composites): the smallest within 0.005 of the best mean slope.
3. Smallest neighbourhood (2 to 10 composites), on positions anywhere in the domain: the largest
   that still estimates 95 % of the blocks that the most permissive minimum estimates.
4. Discretisation: the fewest points whose block variance is within 1 % of the finest candidate
   (8 x 8 x 4) for every domain model.

The weight that simple kriging gives to the mean and the sum of the negative kriging weights are
reported for every candidate.

**Parent cells and sub-blocks (AC29).** The block model keeps its 10 m sub-blocks (geology and the
volume at contacts are resolved at 10 m). Each domain is estimated once per parent cell that holds
at least one of its sub-blocks, at parent support with the chosen discretisation; the sub-blocks
of that domain inherit the estimate. The classification, also inherited, is then smoothed by a
majority filter over three parent cells per bench (two passes), so the classes form contiguous
volumes (AC33).

**Contact boundary (AC30).** For holes that cross the POR / HALO contact, the along-hole distance
of each composite to the nearest change of domain is signed and the mean grade is profiled in 8 m
bins to 80 m on either side. The boundary is hard if the step at the contact is at least half the
far-field contrast; otherwise it is soft and each domain also uses the composites of the other
that lie within the sharing distance (the farthest bin, on the shorter side, whose mean is closer
to the contact mean than to its own far-field mean). The profile decides by default; the
configuration can force hard or soft.

**Validation at the support of the estimate (AC31).** The 10 m true grade of every estimated
sub-block is averaged over the sub-blocks of each parent cell and domain, the volume that inherits
one estimate, and compared with that estimate. Swaths use informed blocks only (Inferred or
better), with the nearest-neighbour (polygonal, declustered) reference and composite counts per
slice. Leave-one-hole-out cross-validation re-estimates each hole's composites from the other
holes of the domain at point support.

## Consequences

On the default data the analysis chooses a **30 x 30 x 10 m parent** (one third of the drill
spacing; kriging efficiency 0.847 against a best of 0.849 at 40 m, slope 0.959), **8 to 16
composites** and a **4 x 4 x 2 discretisation**. The contact is gradational: the step at the
contact is 9 % of the far-field contrast, so the boundary is soft with 36 m sharing. The soft
boundary lowers the stock bias against the truth from +0.048 to +0.042 % Cu (OK mean 0.361 to
0.354 % against a true 0.31 %); the rest of the bias comes from the over-extended stock geometry
and stays in TD-007: samples near the contact cannot fix blocks that are modelled as stock far from
any contact.

A parent estimate applies to the whole parent cell, also where a sub-block lies at the edge of its
domain; the sub-block grid only fixes the volume. Swath plots and the mean check now speak about
informed blocks; the global RMSE against the truth is not comparable with the earlier point-support
figure (it is lower partly because the support is larger).
