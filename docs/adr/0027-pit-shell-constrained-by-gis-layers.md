# ADR-0027: The RPEEE pit shell is constrained by the permit and the land-status layers

Status: Accepted (2026-12-11) · Spec 005 AC85-AC86 · Refines ADR-0010 (RPEEE shell) · Uses the
overlays of ADR-0013 and the protection-forest rule of ADR-0020 · Related: ADR-0028 (DTM)

## Context

The shell of ADR-0010 tests reasonable prospects on economics alone. The project also holds the
layers that decide where an open pit may go: the permit boundary, the forest status with a
protection forest where open-pit mining is prohibited (UU 41/1999 Pasal 38(4); ADR-0020), the
spatial plan with a river margin zone, and a neighbouring permit. A shell that crosses another
holder's permit or a protection forest does not have reasonable prospects of eventual economic
extraction, however high its value. All these layers are synthetic and fictional.

## Decision

1. **Four surface constraints, in a stated order** (`estimation.resource.pit.constraints`):
   `permit` (the shell stays inside the permit), `protection_forest` (forest zones with status
   `OPEN_PIT_PROHIBITED`), `river_buffer` (spatial-plan zones coded `PROT`, the river margin, in the
   style of a sempadan sungai) and `neighbour_permit` (every neighbouring permit). An empty list
   restores the shell of ADR-0010. Land parcels and the limited production forest that needs a
   PPKH not yet held are **not** constraints: a parcel can be acquired and a PPKH applied for; the
   project does not decide either. That is an assumption, not a legal opinion.
2. **A column is forbidden whole.** Each constraint polygon is brought into the mine grid through
   the fitted similarity transform and rasterised on the plan columns of the pit grid
   (30 x 30 m): a column is forbidden if it overlaps a no-go zone by more than 0.01 m2, or lies
   outside the permit by more than that. The test is conservative: a column is the smallest unit
   the shell can leave out, so a column partly in a protection forest is not mined at all. Every
   cell of rock in a forbidden column is forbidden; air cells stay free.
3. **Forbidden cells take a big-M value** in the same maximum closure (ADR-0010): minus twice the
   sum of every positive cell value, minus one. No closure that contains one can beat the empty
   pit, so the solver leaves it out together with every cell whose slope precedence needs it, and
   the precedence stays exact. The factor 2 keeps the margin after the solver's integer scaling.
   Dropping the cells from the graph instead would have needed a second precedence structure.
4. **Shells side by side.** The report solves the unconstrained shell, each constraint alone, and
   the constraints cumulatively in the stated order; it tabulates the in-ground tonnes, reported
   tonnes, contained Cu and Au and value lost to each, alone (against the unconstrained shell) and
   cumulatively (against the shell before it, so the rows add up to the total). **The statement is
   reported inside the constrained shell.** Files: `pit_shells.csv`, `pit_constraint_losses.csv`,
   `pit_shells.npz`.
5. **On the map and in the database.** `pgm gis` publishes `bm_pit_shell_pl` (the plan footprint
   of both shells, with their geodesic overlap with each constraint layer, applied or not) and
   `bm_pit_floor_pl3d` (the stepped floor, a drawing aid not loaded into PostGIS); the A3 permit
   sheet outlines both shells; the PostGIS function `pit_shell_overlap` and the view
   `v_pit_shell_overlap` recompute the overlaps and are tested live against the pipeline.
6. **The river-buffer width is illustrative.** The synthetic river margin is a 90 m band; no
   regulation on river-margin widths was verified for this repository, and the configuration
   says so. ADR-0020's citations cover the protection forest only.

## Consequences

On the default data (run of 2026-12-11) the river buffer is the only constraint that binds. The
band crosses the unconstrained shell, which therefore cannot be widened across it to reach the
deeper stock: alone it removes 29 Mt of the 60 Mt reported (79 kt Cu, 250 koz Au, US$270 M of
undiscounted value). The protection forest and the neighbouring permit lie outside the block
model, so they cannot bite on this shell; the permit boundary forbids one column of rock that the
shell never reached. The statement falls to **31 Mt at 0.22 % Cu and 0.23 g/t Au (67 kt Cu,
224 koz Au)** inside a shell of 140 Mt in the ground (strip ratio 3.7). The cumulative order
therefore changes nothing here; it would matter if two constraints overlapped.

The column test inflates a narrow zone by up to one column on each side: on 30 m columns the 90 m
band forbids 187 columns of rock (about 17 ha). The constraint is a screening of where the land
status bites, not mine planning: no setback, ramp, haul road, waste dump or river diversion is
designed, and whether a river may be diverted or a constraint lifted is not assessed (TD-001,
TD-027). The shell is still bounded by the block-model extent.

The shell is solved 2n times for n constraints (8 times for 4): `pgm report` took 21 to 33 s on
the default data in this workstream, against about 10 s before.
