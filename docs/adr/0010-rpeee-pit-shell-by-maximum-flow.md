# ADR-0010: RPEEE pit shell as a maximum closure solved by maximum flow

Status: Accepted (2026-12-10) · Spec 003 AC32-AC33 · Resolves TD-001 for the RPEEE test only

## Context

The illustrative resource was reported above Cu cut-offs over every classified block, without a
test of reasonable prospects for eventual economic extraction (RPEEE). Pit optimisation had been
deferred as TD-001, for lack of a pit optimiser among the dependencies. The Cu cut-off treated
oxide, supergene and hypogene material alike, although only sulphides respond to flotation.

## Decision

**Ultimate pit (AC32).** The Lerchs-Grossmann ultimate pit is the maximum-value closure of the
blocks under the slope precedence. It is solved as a minimum cut (Picard 1976): a source arc to
every positive block with its value as capacity, an arc from every negative block to the sink, and
an infinite arc from each block to every block that must be mined first. After
`scipy.sparse.csgraph.maximum_flow` (integer capacities: values are scaled so the positive total is
about 10^8 units), the blocks still reachable from the source in the residual graph form the pit.
SciPy is already a dependency; nothing is added. The solver sits behind a `ClosureSolver` port and
is tested against brute force on small instances.

**Blocks and precedence.** Pit cells of 30 x 30 x 10 m (the estimation parent) aggregate the value
of their sub-blocks. A cell needs the cell straight above it and, on each bench `m` above, the
cells whose horizontal offset first falls inside a 45 degree cone (`offset <= m x 10 m`);
transitivity completes the cone.

**Economics (illustrative, AC32-AC33).** Cu US$9,000/t, Au US$2,300/oz, 90 % payable after
treatment, refining and freight; mining US$2/t, processing US$8/t, G&A US$1/t; slope 45 degrees.
Flotation recovery per metallurgical domain: hypogene (POR_HYP, HALO_HYP) Cu 88 %, Au 70 %;
supergene Cu 80 %, Au 60 %, reported separately; oxide and leached material get no flotation
recovery and carry no NSR (a heap-leach route would need its own test work). Net smelter return
per tonne = payable x recovered metal value; a block goes to the mill if its NSR pays processing
and G&A (US$9/t, the marginal cut-off), otherwise it is waste. Unclassified material is waste to
the shell. All figures are assumed round numbers, labelled illustrative wherever they appear.

**Statement (AC33).** The headline is the classified material inside the shell at or above the
NSR cut-off, by metallurgical domain and class, rounded to two significant figures (tonnes, NSR,
metal) and two decimals (grades) with the shared `significant` helper, CuEq computed with the
recoveries of each domain. The earlier Cu cut-off tables stay as an unconstrained sensitivity.
The synthetic / not JORC or KCMI / no Competent Person labels stay on every report.

## Consequences

TD-001 is resolved for the RPEEE test: the resource is now constrained by an economic shell. It is
**not** resolved for mine planning: there is no nested-shell or pushback analysis, no schedule,
no discounting, no dilution or mining recovery, no cut-off optimisation and no geotechnical
slope design. On the default data the shell holds about 710 Mt in-ground, of which about 180 Mt at
0.26 % Cu and 0.22 g/t Au is reported (strip ratio about 2.9); these figures follow the assumed
economics and would move with them. The max-flow solve on about 140,000 cells takes seconds.
