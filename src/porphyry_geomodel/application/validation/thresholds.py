"""Thresholds of the plausibility rules (spec 004, AC61).

Every value is a setting (``validation:`` in ``configs/*.yaml``), not a constant in a rule. The
comment on each field says where the number comes from. None of them is a regulatory limit: they
are alert levels that ask a person to look, and a project with real survey or laboratory data
should replace them with its own.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ValidationThresholds:
    """Alert levels of the plausibility rules."""

    # Survey sanity ---------------------------------------------------------------------------
    # Assumed alert level for diamond holes: a hole that bends by more than 3 deg in 30 m is
    # unusual and its survey is worth a second look. The clean synthetic holes peak at 1.4.
    dogleg_max_deg_per_30m: float = 3.0
    # Assumed: two consecutive stations (30 m apart) whose azimuth differs by more than 10 deg.
    # The clean synthetic holes peak at 2.2 deg. Skipped near vertical, see the next field.
    azimuth_jump_max_deg: float = 10.0
    # The azimuth of a near-vertical hole is poorly defined (it is the direction of a tiny
    # horizontal component), so a jump is not tested at or above this steepness.
    azimuth_jump_max_dip_deg: float = 85.0
    # Assumed: measured dip may differ from the collar's planned dip by this much. The clean
    # synthetic holes differ by at most 4.3 deg.
    dip_envelope_deg: float = 10.0
    # Assay range and unit sanity ---------------------------------------------------------------
    # Chalcopyrite (CuFeS2) holds 34.6 % Cu by stoichiometry (standard atomic weights: Cu 63.546,
    # Fe 55.845, S 32.06). A mixed drill sample above that is massive secondary sulphide at best
    # and, in a porphyry system, almost certainly a unit error (ppm entered as %).
    cu_pct_max: float = 35.0
    # Assumed: a gold grade above 100 g/t is far outside a porphyry Cu-Au deposit, so ppb entered
    # as g/t is the first explanation.
    au_ppm_max: float = 100.0
    # A batch whose median grade is more than this factor above (or below, 1/factor) the median of
    # all assays points at a unit change in the batch. The clean synthetic batches reach 29 times
    # the global median (ore against waste); a % to ppm change is 10 000 times and ppm to ppb 1 000.
    batch_median_ratio_max: float = 100.0
    batch_min_samples: int = 10
    # Sample length --------------------------------------------------------------------------
    # Assumed: a sample longer than 2.5 times, or shorter than a quarter of, the median sample
    # length of its hole. The hole-end remainder (for example 1.4 m for a 2 m hole) stays inside.
    sample_length_max_factor: float = 2.5
    sample_length_min_factor: float = 0.25
    # Density --------------------------------------------------------------------------------
    # Assumed physical range of dry bulk density of rock core in t/m3: 1.5 for porous saprolite
    # or an oxide cap, 4.5 for solid rock rich in sulphide (typical handbook densities: quartz
    # 2.65, chalcopyrite about 4.2, pyrite about 5.0; not re-checked against a cited source).
    density_min_t_m3: float = 1.5
    density_max_t_m3: float = 4.5
