"""Configuration of the plausibility rules (spec 004, AC61): thresholds with their provenance."""

from pydantic import BaseModel, ConfigDict

from porphyry_geomodel.application.validation.thresholds import ValidationThresholds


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

    def thresholds(self) -> ValidationThresholds:
        """The use-case parameter object."""
        return ValidationThresholds(**self.model_dump())
