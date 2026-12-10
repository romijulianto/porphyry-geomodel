# ADR-0017: Phase-2 integration: borrowed variograms, empty soft boundaries, measured density

Status: Accepted (2026-12-11) · Refines ADR-0008 (borrowing), ADR-0009 (contact boundary) and the
tonnage of ADR-0010 · Spec 003 AC54

## Context

The geostatistics workstream (ADR-0008 to ADR-0010) was built and tuned on the old generator. The
data-realism workstream (ADR-0014 to ADR-0016) replaced that generator with a deposit that has a
thin, patchy supergene blanket, logging errors near contacts, a grade step at the stock contact
and a measured density table. Merging the two exposed four places where they did not yet work
together:

1. **Borrowed variograms.** A domain with fewer than `min_composites` (150) composites borrowed the
   model of the largest domain. After the composites shorter than 2 m are excluded (logging
   slivers: of the 156 slivers logged as supergene, 41 % are supergene in the true log), the
   supergene blanket keeps 87 composites in 38 holes. It therefore borrowed the HALO_HYP model: a
   3D body model plunging 60 degrees, used in real coordinates, with HALO's absolute sill
   (a fifth of the supergene variance). That is the treatment ADR-0008 forbids for a thin sheet.
   Fitting the supergene's own model does not work either: its Cu fit fails the misfit criterion
   (0.27 against 0.10) in the fan and in the geological orientation.
2. **A soft boundary that shares nothing.** At the stock contact the step in Cu (-0.111 %) is 39 %
   of the far-field contrast (-0.284 %), under the 50 % threshold, so the rule called the boundary
   soft. But next to the contact the stock side is already closer to its own far-field mean than
   to the contact mean, so the sharing distance came out as 0 m. The report said "soft" for a
   boundary that shared no sample.
3. **Density.** The resource report used assumed densities while the curated database holds 5,686
   Archimedes measurements.
4. **Class smoothing and the low-confidence cap.** The majority filter (AC33) could vote a block
   next to a hole without a survey back up to Indicated after the cap (AC50) had set it to Inferred.

## Decision

1. **A small domain borrows from the fitted domain of the same geometry drilled by the most holes**
   (sheet or body, by the median intersected thickness against `thin_domain_m`; ties go to the
   most composites; without a fitted domain of the same geometry, the domain with the most
   composites). The holes, not the composites down a hole, inform the lateral ranges, so the number
   of holes is the measure of support. The borrower takes the donor's shape (relative nugget,
   ranges, orientation), its nugget and sills are **rescaled to its own variance**, and a borrowing
   sheet is **unfolded against its own base**. `variogram_models.csv` marks the acceptance of a
   borrowed model as the donor's (`pass on OXIDE (borrowed)`), because the borrower's own data were
   never tested against it.
2. **A soft boundary with a zero sharing distance is reported as hard**, with the reason. The
   threshold (`jump_ratio` 0.5) is unchanged; nothing about the estimate changes, only what the
   report claims. On the realistic data this agrees with the generator, which builds a grade step
   at the contact (ADR-0014).
3. **Tonnage uses the measured density per estimation domain**: each measurement takes the domain
   of the logged interval at its midpoint; the mean replaces the assumed density in a domain with
   at least `density_min_measurements` (30) measurements; a domain with fewer keeps its assumed
   value and the report says so. The report lists measurements, mean and source per domain.
4. **The low-confidence cap is applied after the class smoothing**, so no vote can lift it.

## Consequences

On the default data the supergene now borrows the OXIDE model (107 holes; LEACHED has 75), with
nugget and sills multiplied by the ratio of the variances (0.0075 / 0.00032 for Cu), unfolded against its own base. Every fitted model
passes its acceptance criteria; OK beats NN against the truth globally and in every domain; the
leave-one-hole-out slopes run from 0.79 (leached Cu) to 1.32 (supergene Cu, 87 composites).

**The supergene misses the 5 % mean gate on the default data**: OK is 6.2 % (Cu) and 7.2 % (Au)
below the NN mean of the same blocks. With the HALO model it passed (-0.3 % and -2.4 %), but on a
smaller estimated volume (692 against 882 parent cells) and with a model this ADR rejects. The
miss is not a property of the model: varying the nugget (0 to 0.45 of the sill), the largest
neighbourhood (8 to 24 composites), the search radius (150 to 300 m) and the orientation leaves it
between -4 % and -10 % without a principled setting that brings both metals inside 5 %. It is
data density: two isolated composites own 32 % of the estimated supergene volume as NN polygons.
OK is the closer of the two to the truth (mean 0.054 % Cu against NN 0.058 % and a true 0.039 %;
RMSE 0.047 against 0.059 % Cu). The threshold and the set of gated domains are not changed; the
miss is reported as a warning, as the pipeline already does, and recorded in `limitations.md` and
TD-017. On the coarser pages configuration the supergene passes (-4.1 % and -3.7 %).

The stock contact is reported as a hard boundary. All six estimation domains have at least 30
density measurements, so every tonnage uses measured density (stock 2.74, halo 2.72, supergene
2.57, oxide 2.26, leached 2.05, dyke 2.69 t/m³; the dyke is waste and does not enter the
statement).

The kriging neighbourhood analysis chooses a 20 x 20 x 10 m parent on the realistic data (ADR-0009
recorded 30 x 30 x 10 m on the old data); the rule is unchanged.
