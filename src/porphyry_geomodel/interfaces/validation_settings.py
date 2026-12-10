"""Configuration of the plausibility rules (spec 004, AC61): thresholds with their provenance."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds


class BlindSettings(BaseModel):
    """The blind defect set (AC62): its own seed, its own location, optional counts per type.

    Empty ``counts`` means four defects of every hole-level type and three of every batch-level
    type (``blind_defects.default_counts``). The output folder is git-ignored.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    seed: int = 4410271  # independent of synth.seed and of every offset the generator derives
    out_dir: Path = Path("data/blind")
    counts: dict[str, int] = Field(default_factory=dict)


class ValidationSettings(BaseModel):
    """Alert levels of the plausibility rules; the comments in ``configs/default.yaml`` say where
    each number comes from (the fields below carry the same defaults as ``ValidationThresholds``).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    dogleg_max_deg_per_30m: float = 3.0
    azimuth_jump_max_deg: float = 10.0
    azimuth_jump_max_dip_deg: float = 85.0
    dip_envelope_deg: float = 10.0
    cu_pct_max: float = 35.0
    au_ppm_max: float = 100.0
    batch_median_ratio_max: float = 100.0
    batch_min_samples: int = 10
    sample_length_max_factor: float = 2.5
    sample_length_min_factor: float = 0.25
    density_min_t_m3: float = 1.5
    density_max_t_m3: float = 4.5
    blind: BlindSettings = Field(default_factory=BlindSettings)

    def thresholds(self) -> ValidationThresholds:
        """The use-case parameter object."""
        return ValidationThresholds(**self.model_dump(exclude={"blind"}))
