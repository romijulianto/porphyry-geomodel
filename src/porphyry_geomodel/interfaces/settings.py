"""Validated settings loaded from ``configs/*.yaml`` (pydantic-settings)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict
from pydantic_settings import BaseSettings, SettingsConfigDict

from porphyry_geomodel.application.settings import CompositeSettings, QaqcThresholds
from porphyry_geomodel.domain.compositing import CompositingParams
from porphyry_geomodel.domain.grades import DetectionLimits
from porphyry_geomodel.domain.qaqc_actions import FailedBatchPolicy
from porphyry_geomodel.domain.umpire import UmpireLimits
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.interfaces.estimation_settings import EstimationSettings
from porphyry_geomodel.interfaces.geomodel_settings import ModellingSettings
from porphyry_geomodel.interfaces.gis_settings import GisSettings
from porphyry_geomodel.interfaces.site_settings import SiteSettings
from porphyry_geomodel.interfaces.validation_settings import ValidationSettings


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PathsSettings(_Model):
    """Input and output locations (relative paths are resolved from the working directory)."""

    raw_dir: Path = Path("data/raw")
    truth_dir: Path = Path("data/raw/truth")
    processed_dir: Path = Path("data/processed")
    outputs_dir: Path = Path("outputs")


class QaqcSettings(_Model):
    """QA/QC control limits."""

    warn_sd: float = 2.0
    fail_sd: float = 3.0
    blank_multiplier: float = 5.0
    duplicate_hard_max: float = 0.10
    duplicate_min_dl_multiplier: float = 10.0
    field_hard_max: float = 0.20
    coarse_hard_max: float = 0.10
    pulp_hard_max: float = 0.05
    mislabel_sd: float = 3.0
    moving_window: int = 5
    adjacent_samples: int = 2
    failed_batch_policy: Literal["quarantine", "include_flagged"] = "quarantine"
    # Umpire check alert levels (assumed, not a standard; see docs/data-quality.md)
    umpire_bias_pct_max: float = 5.0
    umpire_hard_p90_max: float = 0.10
    umpire_slope_tolerance: float = 0.05
    umpire_min_pairs: int = 20
    umpire_min_dl_multiplier: float = 5.0


class CompositeConfig(_Model):
    """Compositing, BDL and capping parameters."""

    length_m: float = 4.0
    min_residual_fraction: float = 0.5
    min_coverage_fraction: float = 0.5
    residual: Literal["merge", "keep"] = "merge"
    cap_cu_percentile: float = 99.5
    cap_au_percentile: float = 99.5
    cap_min_count: int = 30


class Settings(BaseSettings):
    """The whole configuration. Environment variables with prefix ``PGM_`` can override it."""

    model_config = SettingsConfigDict(env_prefix="PGM_", env_nested_delimiter="__", extra="forbid")

    synth: SyntheticConfig = SyntheticConfig()
    paths: PathsSettings = PathsSettings()
    qaqc: QaqcSettings = QaqcSettings()
    composite: CompositeConfig = CompositeConfig()
    gis: GisSettings = GisSettings()
    modelling: ModellingSettings = ModellingSettings()
    estimation: EstimationSettings = EstimationSettings()
    site: SiteSettings = SiteSettings()
    validation: ValidationSettings = ValidationSettings()

    @classmethod
    def from_yaml(cls, path: Path) -> "Settings":
        """Load and validate a YAML configuration file."""
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(**data)

    def qaqc_thresholds(self) -> QaqcThresholds:
        """Map the QA/QC settings onto the use-case parameter object."""
        q = self.qaqc
        return QaqcThresholds(
            warn_sd=q.warn_sd,
            fail_sd=q.fail_sd,
            blank_multiplier=q.blank_multiplier,
            duplicate_hard_max=q.duplicate_hard_max,
            duplicate_min_dl_multiplier=q.duplicate_min_dl_multiplier,
            field_hard_max=q.field_hard_max,
            coarse_hard_max=q.coarse_hard_max,
            pulp_hard_max=q.pulp_hard_max,
            mislabel_sd=q.mislabel_sd,
            moving_window=q.moving_window,
            adjacent_samples=q.adjacent_samples,
            failed_batch_policy=FailedBatchPolicy(q.failed_batch_policy),
            detection_limits=self.detection_limits(),
            umpire=UmpireLimits(
                bias_pct_max=q.umpire_bias_pct_max,
                hard_p90_max=q.umpire_hard_p90_max,
                slope_tolerance=q.umpire_slope_tolerance,
                min_pairs=q.umpire_min_pairs,
                min_dl_multiplier=q.umpire_min_dl_multiplier,
            ),
        )

    def detection_limits(self) -> DetectionLimits:
        """Detection limits come from the generator's grade configuration."""
        return DetectionLimits(cu_pct=self.synth.grade.cu_dl, au_ppm=self.synth.grade.au_dl)

    def composite_settings(self) -> CompositeSettings:
        """Map the compositing settings onto the use-case parameter object."""
        c = self.composite
        return CompositeSettings(
            compositing=CompositingParams(
                length_m=c.length_m,
                min_residual_fraction=c.min_residual_fraction,
                min_coverage_fraction=c.min_coverage_fraction,
                residual=c.residual,
            ),
            detection_limits=self.detection_limits(),
            cap_cu_percentile=c.cap_cu_percentile,
            cap_au_percentile=c.cap_au_percentile,
            cap_min_count=c.cap_min_count,
        )
